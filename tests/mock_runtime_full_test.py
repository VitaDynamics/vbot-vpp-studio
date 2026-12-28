"""Comprehensive protocol-level integration tests for simulator/mock_runtime."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import importlib.util
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
import uuid
import wave

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "sdk" / "python"))

from simulator.mock_runtime import MockVppHost  # noqa: E402
from simulator.mock_runtime.state import DEFAULT_JPEG  # noqa: E402
from vbot_app_sdk import AppError, CallContext, models  # noqa: E402
from vbot_app_sdk.screen import SlideItem, Transition  # noqa: E402


def _make_wav(path: Path, duration_ms: int = 200) -> None:
    frames = int(16000 * duration_ms / 1000)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * frames)


def _load_recipe(slug: str):
    path = REPO_ROOT / "recipes" / slug / "recipe.py"
    spec = importlib.util.spec_from_file_location(f"recipe_{slug.replace('-', '_')}", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


class MockRuntimeFullTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Avoid debug-mode traceback collection in timing-sensitive IOCP tests.
        if sys.platform == "win32":
            asyncio.get_running_loop().set_debug(False)

    async def test_capability_enforcement_blocks_undeclared(self):
        async with MockVppHost(capabilities={"robot.operations.v1"}, enforce_capabilities=True) as host:
            with self.assertRaises(AppError) as ctx_err:
                await host.robot.speak(uuid.uuid4().hex, "未声明能力", CallContext.new())
            self.assertEqual(ctx_err.exception.code, "CAPABILITY_NOT_DECLARED")

    async def test_control_tts_pcm_and_focus_preemption(self):
        async with MockVppHost() as host:
            # 1. Runtime ready & capabilities
            await host.runtime.ready()
            self.assertTrue(host.audit.ready_called)
            caps = await host.robot.capabilities(CallContext.new())
            self.assertTrue(caps["display_available"])
            actions = await host.robot.actions.list(CallContext.new())
            expressions = await host.robot.expression.list(CallContext.new())
            self.assertEqual(len(actions), 22)
            self.assertEqual(len(expressions), 22)
            self.assertTrue(all(list(e.keys()) == ["name"] for e in expressions))
            self.assertTrue(all(list(e.keys()) == ["name"] for e in caps["expressions"]))

            # Numeric expression IDs are rejected by the public SDK
            with self.assertRaises(AppError) as expr_err:
                await host.robot.expression.show(1, uuid.uuid4().hex, CallContext.new())
            self.assertEqual(expr_err.exception.code, "BAD_REQUEST")

            # 2. Recipe 01: actions + expression + ear_light + head + input interrupt + random mix
            r01 = _load_recipe("01-actions-expression-earlight")
            res1 = await r01.run_show(host.robot, CallContext.new(), duration_ms=1000)
            self.assertGreaterEqual(res1["completed"], 3)
            self.assertFalse(res1["interrupted"])
            combo = await r01.run_random_combo(host.robot, CallContext.new(), count=2, step_ms=500)
            self.assertEqual(len(combo), 2)

            # Stand & lie down + input interrupt trigger
            tid = uuid.uuid4().hex
            init_in = await host.robot.watch_input(tid, CallContext.new())
            new_epoch = host.device.trigger_input_interrupt()
            cur_in = await host.robot.input_state(CallContext.new())
            self.assertNotEqual(init_in["epoch"], cur_in["epoch"])
            self.assertEqual(cur_in["epoch"], new_epoch)
            stand_op = await host.robot.motion.stand(tid, CallContext.new())
            self.assertEqual((await stand_op.wait(timeout=5))["state"], "completed")
            await host.robot.cancel_task(tid, CallContext.new())

            # 3. Recipe 02: TTS + 16kHz PCM streaming + focus
            r02 = _load_recipe("02-tts-and-pcm-streaming")
            pcm_bytes = b"\x01\x00" * 640  # 2 frames (40 ms)
            res2 = await r02.speak_and_stream_pcm(host.robot, pcm_bytes, CallContext.new(), intro="测试播报")
            self.assertEqual(res2["frames"], 2)
            self.assertEqual(res2["focus_state"], "active")
            self.assertEqual(host.audit.speeches[-1]["text"], "测试播报")

            # 4. Audio focus preemption via watch_focus()
            tid2 = uuid.uuid4().hex
            sess = await host.robot.open_audio(tid2, 3200, CallContext.new())
            await sess.write(1, b"\x00" * 640)
            states = []

            async def preempt_soon():
                await asyncio.sleep(0.05)
                host.device.preempt_audio_focus("focus_lost")

            preempt_task = asyncio.create_task(preempt_soon())
            async for fstate in sess.watch_focus():
                states.append((fstate.state, fstate.reason))
            await preempt_task
            await sess.close()
            await host.robot.cancel_task(tid2, CallContext.new())
            self.assertEqual(states[-1], ("released", "focus_lost"))

    async def test_usb_file_audio_screen_and_video(self):
        with tempfile.TemporaryDirectory() as usb_tmp:
            usb_dir = Path(usb_tmp)
            _make_wav(usb_dir / "track1.wav", duration_ms=100)
            _make_wav(usb_dir / "track2.wav", duration_ms=100)
            (usb_dir / "clip.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)

            async with MockVppHost(file_playback_speed=20.0) as host:
                host.device.mount_usb(usb_dir)

                # Recipe 03: USB scan + read + set_file_volume + play_file
                r03 = _load_recipe("03-usb-music-web-player")
                res3 = await r03.play_usb_tracks(host.robot, volume_percent=65)
                self.assertEqual(res3["tracks"], 2)
                self.assertEqual(res3["volume"], 65)
                self.assertTrue(res3["output_started"])
                self.assertEqual(res3["header_bytes"], 16)

                # Test natural end + play_next_if_uninterrupted
                vol = await host.robot.storage.usb.snapshot()
                wavs = [e async for e in host.robot.storage.usb.list_files(vol) if e.name.endswith(".wav")]
                pb1 = await host.robot.audio.play_file(wavs[0].file)
                await pb1.wait_started(timeout=5)
                end1 = await pb1.finished()
                self.assertEqual(end1.state, "completed")
                pb2 = await pb1.play_next_if_uninterrupted(wavs[1].file)
                await pb2.wait_started(timeout=5)
                await pb2.stop()

                # USB unmount invalidates old ref
                host.device.unmount_usb()
                with self.assertRaises(AppError) as err:
                    await host.robot.storage.usb.read(wavs[0].file, offset=0, size=8)
                self.assertEqual(err.exception.code, "SOURCE_GONE")

                # Recipe 04: Screen bytes upload (SCM_RIGHTS) + slideshow + cover policy + video
                video_in_data = host.data_dir / "demo.mp4"
                video_in_data.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
                r04 = _load_recipe("04-screen-slideshow-and-video")
                res4 = await r04.demo_screen_and_video(host.robot, DEFAULT_JPEG, Path("/data/demo.mp4"))
                self.assertTrue(res4["image_shown"])
                self.assertTrue(res4["video_shown"])
                self.assertEqual(res4["video_final"], "stopped")

                # Cover policy pause/resume
                sc = await host.robot.screen.show_image(DEFAULT_JPEG, duration_ms=5000, on_covered="pause")
                host.device.set_screen_covered(True)
                st_cov = await sc.state()
                self.assertEqual(st_cov.state, "paused")
                self.assertEqual(st_cov.pause_reason, "covered")
                host.device.set_screen_covered(False)
                st_vis = await sc.state()
                self.assertEqual(st_vis.state, "showing")
                await sc.stop()

    async def test_power_monitor_cancellation(self):
        recipe = _load_recipe("11-timezone-and-power")

        async def frames():
            if cancel_at == "frame":
                asyncio.get_running_loop().call_soon(monitor.cancel)
            yield False
            try:
                await asyncio.Future()
            finally:
                # The heartbeat timed out. Stop the monitor while the read is closing.
                monitor.cancel()
                await asyncio.sleep(0)
                if cancel_at == "async_pause":
                    queue.get_nowait()  # Free space for the pending pause notification.
                updates.append("closed")

        @asynccontextmanager
        async def watch():
            yield frames()

        async def on_change(value):
            if cancel_at == "async_pause":
                await queue.put(value)
            updates.append(value)
            if value is False and cancel_at == "callback":
                monitor.cancel()
                await asyncio.sleep(0)

        robot = SimpleNamespace(system=SimpleNamespace(watch_power_saving=watch))
        for cancel_at, expected in (
            ("frame", []),
            ("callback", [False, None]),
            ("cleanup", [False, None, "closed"]),
            ("async_pause", [False, "closed", None]),
        ):
            with self.subTest(cancel_at=cancel_at):
                queue = asyncio.Queue(maxsize=1)
                updates = []
                monitor = asyncio.create_task(recipe.monitor_power(robot, on_change))
                with self.assertRaises(asyncio.CancelledError):
                    await monitor
                self.assertEqual(updates, expected)

    async def test_power_saving_is_explicit_and_independent_of_status(self):
        recipe = _load_recipe("11-timezone-and-power")
        self.assertIsNotNone(recipe.local_now().utcoffset())
        self.assertEqual(recipe.city_now("Europe/London").tzinfo.key, "Europe/London")
        read = {"device.data.v1", "system.power_state.v1"}
        async with MockVppHost(capabilities=read, enforce_capabilities=True) as host:
            cap = "system.power_state.v1"
            info = await host.robot.data.describe(cap, CallContext.new())
            self.assertEqual(info["kind"], "state")
            self.assertEqual(info["operations"], ["get", "subscribe"])
            initial = await host.robot.data.get(cap, CallContext.new())
            self.assertIs(initial.value.in_power_saving, False)
            self.assertEqual(initial.metadata.capability, cap)
            record = host.device.get_state_record(cap)
            record["host_received_monotonic_ns"] -= 3_000_000_000
            with self.assertRaises(AppError) as stale:
                await host.robot.data.get(cap, CallContext.new(), timeout_ms=30)
            self.assertEqual(stale.exception.code, "STALE_DATA")
            fresh = await host.robot.data.get(cap, CallContext.new())
            self.assertGreater(fresh.metadata.source_sequence, initial.metadata.source_sequence)
            self.assertFalse(host.device._subscribers[cap])
            for code in ("NO_DATA", "STALE_DATA"):
                host.device.inject_source_fault(cap, code)
                with self.assertRaises(AppError) as missing:
                    await host.robot.data.get(cap, CallContext.new())
                self.assertEqual(missing.exception.code, code)
            host.device.clear_source_fault(cap)
            with self.assertRaises(AppError) as unsupported:
                await host.robot.data.query(cap, {}, CallContext.new())
            self.assertEqual(unsupported.exception.code, "INVALID_OPERATION")
            with self.assertRaises(AppError) as denied:
                await recipe.request_power_change(host.robot, True)
            self.assertEqual(denied.exception.code, "CAPABILITY_NOT_DECLARED")
            self.assertIsNone(host.device.power_saving_request)
            async with host.robot.system.watch_power_saving() as states:
                self.assertIs(await asyncio.wait_for(anext(states), 2), False)
                self.assertIs(await asyncio.wait_for(anext(states), 2), False)
                host.device.set_power_saving(True)
                host.device.set_power_saving(False)
                self.assertIs(await asyncio.wait_for(anext(states), 1), True)
                self.assertIs(await asyncio.wait_for(anext(states), 1), False)

            updates = asyncio.Queue()
            monitor = asyncio.create_task(recipe.monitor_power(host.robot, updates.put))
            try:
                self.assertIs(await asyncio.wait_for(updates.get(), 2), False)
                host.device.inject_source_fault(cap)
                self.assertIsNone(await asyncio.wait_for(updates.get(), 4))
                host.device.clear_source_fault(cap)
                self.assertIs(await asyncio.wait_for(updates.get(), 2), False)
                host.device.set_power_saving(False)
                host.device.set_power_saving(True)
                self.assertIs(await asyncio.wait_for(updates.get(), 1), True)
            finally:
                monitor.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await monitor

        control = {"system.power_control.v1"}
        async with MockVppHost(capabilities=control, enforce_capabilities=True) as host:
            with self.assertRaises(AppError) as denied:
                await host.robot.data.get(cap, CallContext.new())
            self.assertEqual(denied.exception.code, "CAPABILITY_NOT_DECLARED")
            with self.assertRaises(AppError) as denied:
                async with host.robot.system.watch_power_saving():
                    self.fail("control permission cannot subscribe")
            self.assertEqual(denied.exception.code, "CAPABILITY_NOT_DECLARED")
            for value in (1, "false", None):
                with self.assertRaises(AppError) as invalid:
                    await host.robot.system.set_power_saving(value)
                self.assertEqual(invalid.exception.code, "BAD_REQUEST")
            self.assertIsNone(host.device.power_saving_request)
            await recipe.request_power_change(host.robot, True)
            self.assertIs(host.device.power_saving_request, True)

        async with MockVppHost(capabilities=read | control, enforce_capabilities=True) as host:
            async with host.robot.system.watch_power_saving() as states:
                for enabled in (True, False):
                    self.assertIsNone(await host.robot.system.set_power_saving(enabled))
                    self.assertIs(host.device.power_saving_request, enabled)
                    # Acceptance alone must not change the next heartbeat.
                    self.assertIs(await asyncio.wait_for(anext(states), 2), not enabled)
                    host.device.set_power_saving(enabled)
                    self.assertIs(await asyncio.wait_for(anext(states), 1), enabled)
                    snapshot = await host.robot.data.get(cap, CallContext.new())
                    self.assertIs(snapshot.value.in_power_saving, enabled)

    async def test_device_data_events_queries_and_binary_streams(self):
        async with MockVppHost() as host:
            # Recipe 05: all StateReaders + snapshot
            host.device.set_battery(soc_percent=42.0, charge_state="CHARGING")
            host.device.set_detections([{"class_id": "person", "score": 0.95, "bbox": {"center_x": 300, "center_y": 200, "width": 100, "height": 220}}])
            r05 = _load_recipe("05-sensors-and-events-monitor")
            res5 = await r05.read_all_states(host.robot)
            self.assertEqual(res5["soc"], 42.0)
            self.assertEqual(res5["detections"], 1)

            # Live StateReader.watch + EventReader.events
            async with host.robot.battery.watch(CallContext.new()) as sub:
                first = await anext(sub)
                self.assertEqual(first.value.soc_percent, 42.0)
                host.device.set_battery(soc_percent=41.0)
                second = await anext(sub)
                self.assertEqual(second.value.soc_percent, 41.0)

            async with host.robot.input.touch.events(CallContext.new()) as touch_sub, \
                       host.robot.input.buttons.events(CallContext.new()) as btn_sub, \
                       host.robot.vision.poses.events(CallContext.new()) as pose_sub, \
                       host.robot.speech.events(CallContext.new()) as speech_sub:
                host.device.emit_touch()
                host.device.emit_button("DoubleClickOn")
                host.device.emit_pose(score=0.88)
                host.device.emit_speech_wakeup("小维", doa_angle=90)
                host.device.emit_speech_asr("打开音乐")
                host.device.emit_speech_capture("CaptureEnded", outcome="ok")

                t_ev = await anext(touch_sub)
                b_ev = await anext(btn_sub)
                p_ev = await anext(pose_sub)
                s1 = await anext(speech_sub)
                s2 = await anext(speech_sub)
                s3 = await anext(speech_sub)

                self.assertEqual(t_ev.value.since_boot_count, 1)
                self.assertEqual(b_ev.value.command, models.TagInteractionCommand.DoubleClickOn)
                self.assertAlmostEqual(p_ev.value.score, 0.88, places=2)
                self.assertEqual(s1.kind, "wakeup")
                self.assertEqual(s2.kind, "agent_asr")
                self.assertEqual(s2.event.text, "打开音乐")
                self.assertEqual(s3.kind, "capture")

            # Recipe 06: calibration, motor firmware, JPEG capture, H.265 stream, mic PCM
            r06 = _load_recipe("06-camera-and-audio-streams")
            res6 = await r06.sample_media_inputs(host.robot)
            self.assertEqual(res6["cal_width"], 1280)
            self.assertEqual(res6["motor_count"], 4)
            self.assertEqual(res6["jpeg_bytes"], len(DEFAULT_JPEG))
            self.assertGreater(res6["h265_bytes"], 0)
            self.assertEqual(res6["mic_channels"], 6)

            # JPEG 1 Hz rate limit check
            with self.assertRaises(AppError) as rl:
                await host.robot.camera.capture_jpeg(CallContext.new())
            self.assertEqual(rl.exception.code, "RATE_LIMITED")

            # Remote ADPCM utterances
            async with host.robot.audio.remote.utterances(CallContext.new()) as utt_stream:
                asyncio.get_running_loop().call_later(0.05, host.device.push_remote_utterance)
                utt = await anext(utt_stream)
                self.assertGreater(utt.duration_ms, 900)
                self.assertEqual(utt.end_reason, "released")

            # Generic discover / describe / diagnostics
            disc = await host.robot.data.discover(CallContext.new())
            self.assertGreater(len(disc["capabilities"]), 10)
            desc = await host.robot.data.describe("sensor.bms_state.v1", CallContext.new())
            self.assertTrue(desc["available"])
            self.assertEqual(desc["max_hz"], 10)
            self.assertEqual(desc["limits"]["max_hz"], 10)
            diag = await host.robot.data.diagnostics(CallContext.new())
            self.assertIn("active_subscriptions", diag)

            # Out-of-range max_hz rejected by host with BAD_REQUEST (no silent clamping)
            with self.assertRaises(AppError) as bms_hz_err:
                async with host.robot.battery.watch(CallContext.new(), max_hz=20):
                    pass
            self.assertEqual(bms_hz_err.exception.code, "BAD_REQUEST")
            with self.assertRaises(AppError) as h265_hz_err:
                async with host.robot.streams.open("camera.left.video.h265.quarter.v1", CallContext.new(), max_hz=10):
                    pass
            self.assertEqual(h265_hz_err.exception.code, "BAD_REQUEST")

    async def test_teleop_session_move_for_posture_and_preemption(self):
        # 1. Capability enforcement blocks undeclared robot.teleop.v1
        async with MockVppHost(capabilities={"robot.operations.v1"}) as restricted:
            with self.assertRaises(AppError) as err:
                async with restricted.robot.teleop.session(uuid.uuid4().hex, CallContext.new()):
                    pass
            self.assertEqual(err.exception.code, "CAPABILITY_NOT_DECLARED")

        # 2. Full teleop flow: set, deadzone, move_for, stop, state, posture check, manual preemption
        async with MockVppHost(capabilities={"robot.teleop.v1", "robot.operations.v1"}) as host:
            # Posture not ready rejects acquisition
            host.device.set_motion(posture="LYING", motion="IDLE")
            with self.assertRaises(AppError) as p_err:
                async with host.robot.teleop.session(uuid.uuid4().hex, CallContext.new()):
                    pass
            self.assertEqual(p_err.exception.code, "POSTURE_NOT_READY")

            # Standing ready succeeds
            host.device.set_motion(posture="STANDING", motion="IDLE")
            async with host.robot.teleop.session(uuid.uuid4().hex, CallContext.new()) as teleop:
                # Deadzone < 0.12 normalizes to 0.0
                r1 = await teleop.set(vx=0.05, vy=-0.05, wz=0.0)
                self.assertEqual(r1["status"], "ACCEPTED_LOCAL")
                await asyncio.sleep(0.05)
                await teleop.move_for(vx=0.5, duration_ms=120)
                st = await teleop.state()
                self.assertEqual(st["phase"], "ACTIVE")
                self.assertGreaterEqual(st["last_seq"], 3)

                # Verify audit recorded deadzone zeroing and nonzero frames
                sess = host.audit.teleop_sessions[teleop.teleop_id]
                self.assertTrue(any(f["vx"] == 0.5 for f in sess["frames"]))
                self.assertEqual(sess["frames"][-1]["vx"], 0.0)

                # Simulate manual controller preemption
                host.device.preempt_teleop("manual_override")
                await asyncio.sleep(0.05)
                with self.assertRaises(AppError) as pre_err:
                    await teleop.set(vx=0.3)
                self.assertEqual(pre_err.exception.code, "TELEOP_PREEMPTED")

            # Recipe 09 runs cleanly end-to-end
            r09 = _load_recipe("09-teleop-joystick-control")
            res9 = await r09.run_teleop_sequence(host.robot)
            self.assertEqual(res9["phase"], "ACTIVE")
            self.assertGreaterEqual(res9["last_seq"], 5)

    async def test_bev_map_and_depth_streams(self):
        # 1. Capability enforcement blocks undeclared BEV / depth
        async with MockVppHost(capabilities={"device.streams.v1"}) as restricted:
            with self.assertRaises(AppError) as err_bev:
                async with restricted.robot.vision.open_bev_map(CallContext.new()):
                    pass
            self.assertEqual(err_bev.exception.code, "CAPABILITY_NOT_DECLARED")
            with self.assertRaises(AppError) as err_depth:
                async with restricted.robot.vision.open_depth(CallContext.new()):
                    pass
            self.assertEqual(err_depth.exception.code, "CAPABILITY_NOT_DECLARED")

        # 2. Full BEV & Depth streaming, validation, degradation, and Recipe 10
        async with MockVppHost(
            capabilities={"device.streams.v1", "perception.bev_map.v1", "perception.depth.v1"}
        ) as host:
            # Invalid max_hz rejected locally by SDK, and > catalog limit (10 Hz) rejected by host
            with self.assertRaises(AppError) as bad_bev:
                host.robot.vision.open_bev_map(CallContext.new(), max_hz=0)
            self.assertEqual(bad_bev.exception.code, "BAD_REQUEST")
            with self.assertRaises(AppError) as bad_depth:
                host.robot.vision.open_depth(CallContext.new(), max_hz=-1.0)
            self.assertEqual(bad_depth.exception.code, "BAD_REQUEST")
            with self.assertRaises(AppError) as over_bev:
                async with host.robot.vision.open_bev_map(CallContext.new(), max_hz=15.0):
                    pass
            self.assertEqual(over_bev.exception.code, "BAD_REQUEST")
            with self.assertRaises(AppError) as over_depth:
                async with host.robot.vision.open_depth(CallContext.new(), max_hz=11.0):
                    pass
            self.assertEqual(over_depth.exception.code, "BAD_REQUEST")

            # Recipe 10 end-to-end (calibrated projection)
            r10 = _load_recipe("10-bev-map-and-depth-streams")
            res10 = await r10.sample_bev_and_depth(host.robot, max_hz=5.0)
            self.assertEqual(res10["bev"]["width"], 128)
            self.assertEqual(res10["bev"]["height"], 128)
            self.assertEqual(res10["bev"]["encoding"], "bev-max-z-u8")
            self.assertEqual(res10["bev"]["frame_id"], "base_link")
            self.assertEqual(res10["bev"]["bytes"], 128 * 128)
            self.assertGreater(res10["bev"]["occupied_cells_front"], 0)
            self.assertAlmostEqual(res10["bev"]["max_height_m"], 0.345, places=3)

            self.assertEqual(res10["depth"]["width"], 640)
            self.assertEqual(res10["depth"]["height"], 480)
            self.assertEqual(res10["depth"]["encoding"], "16UC1")
            self.assertEqual(res10["depth"]["unit"], "mm")
            self.assertEqual(res10["depth"]["center_depth_m"], 1.5)
            self.assertFalse(res10["depth"]["degraded"])
            self.assertEqual(res10["depth"]["point_body"], (1.72, -0.04, 0.12))

            # Nullable camera_calibration graceful degradation
            host.device.default_depth_calibration = None
            res10_deg = await r10.sample_bev_and_depth(host.robot, max_hz=5.0)
            self.assertTrue(res10_deg["depth"]["degraded"])
            self.assertEqual(res10_deg["depth"]["center_depth_m"], 1.5)
            self.assertIsNone(res10_deg["depth"]["point_body"])


if __name__ == "__main__":
    unittest.main()
