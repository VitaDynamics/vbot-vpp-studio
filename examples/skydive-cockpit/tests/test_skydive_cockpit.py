"""End-to-end simulation tests for examples/skydive-cockpit."""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
import unittest

import httpx

from simulator.mock_runtime import SimAppProcess

APP_DIR = Path(__file__).resolve().parents[1]
HAS_DEPS = all(
    importlib.util.find_spec(mod) is not None
    for mod in ("starlette", "uvicorn", "httpx")
)


@unittest.skipUnless(HAS_DEPS, "Install sdk/requirements-dev.lock to run Skydive Cockpit simulation tests")
class SkydiveCockpitTest(unittest.TestCase):
    def test_cockpit_gateway_drive_brake_action_and_speak(self):
        async def run():
            async with SimAppProcess(APP_DIR) as sim:
                self.assertTrue(sim.host.audit.ready_called)
                sim.host.device.set_battery(soc_percent=84.5)
                sim.host.device.set_motion(posture="STANDING")
                await asyncio.sleep(0.25)
                gw = sim.gateway_url()

                async with httpx.AsyncClient(timeout=10.0) as client:
                    # 1. Gateway root HTML & static assets
                    r_idx = await client.get(gw)
                    self.assertEqual(r_idx.status_code, 200)
                    self.assertIn("VBOT SKYDIVE COCKPIT", r_idx.text)

                    r_js = await client.get(gw + "assets/app.js")
                    self.assertEqual(r_js.status_code, 200)
                    self.assertIn("./api/move", r_js.text)

                    # 2. Status, live H.265 fMP4 stream, and on-demand camera snapshot
                    r_st = await client.get(gw + "api/status")
                    self.assertEqual(r_st.status_code, 200)
                    status = r_st.json()
                    instance_id = status["instance_id"]
                    self.assertEqual(status["app_id"], "skydive-cockpit")
                    self.assertEqual(status["route_state"], "ready")
                    self.assertEqual(status["perception"]["posture"], "STANDING")
                    self.assertTrue(status["perception"]["video"]["ready"])
                    self.assertTrue(status["perception"]["video"]["codec"].startswith("hvc1."))

                    # Verify fMP4 stream yields ftyp + moov (hvc1/hvcC) + moof + mdat
                    collected = bytearray()
                    async with client.stream("GET", gw + "api/video.mp4") as resp:
                        self.assertEqual(resp.status_code, 200)
                        self.assertEqual(resp.headers["content-type"], "video/mp4")
                        async for chunk in resp.aiter_bytes():
                            collected.extend(chunk)
                            if b"mdat" in collected:
                                break
                    self.assertIn(b"ftyp", collected)
                    self.assertIn(b"moov", collected)
                    self.assertIn(b"hvcC", collected)
                    self.assertIn(b"moof", collected)
                    self.assertIn(b"mdat", collected)
                    # Verify ISO BMFF v0 tkhd (92 bytes) and mvhd (108 bytes) sizes
                    tkhd_idx = collected.find(b"tkhd")
                    mvhd_idx = collected.find(b"mvhd")
                    self.assertEqual(int.from_bytes(collected[tkhd_idx - 4:tkhd_idx], "big"), 92)
                    self.assertEqual(int.from_bytes(collected[mvhd_idx - 4:mvhd_idx], "big"), 108)

                    r_jpg = await client.get(gw + "api/camera.jpg")
                    self.assertEqual(r_jpg.status_code, 200)
                    self.assertEqual(r_jpg.headers["content-type"], "image/jpeg")
                    self.assertTrue(r_jpg.content.startswith(b"\xff\xd8"))

                    # 3. Stale instance protection returns 409
                    r_stale = await client.post(
                        gw + "api/stop",
                        headers={"X-VPP-Instance": "wrong-instance-id"},
                    )
                    self.assertEqual(r_stale.status_code, 409)
                    self.assertEqual(r_stale.json()["code"], "STALE_INSTANCE")

                    hdr = {"X-VPP-Instance": instance_id}

                    # 4. Discrete teleop step (turn left) succeeds and updates odometry/audit
                    r_turn = await client.post(gw + "api/move", json={"preset": "turn_left"}, headers=hdr)
                    self.assertEqual(r_turn.status_code, 200, r_turn.text)
                    self.assertTrue(r_turn.json()["ok"])
                    self.assertGreaterEqual(len(sim.host.audit.teleop_sessions), 1)

                    # 5. Auto-brake blocks forward motion when depth/BEV shows obstacle at 0.32m
                    sim.host.device.set_depth_distance_mm(320)
                    sim.host.device.set_bev_obstacle(0.35, 0.0)
                    await asyncio.sleep(0.4)
                    r_blocked = await client.post(gw + "api/move", json={"preset": "forward"}, headers=hdr)
                    self.assertEqual(r_blocked.status_code, 409, r_blocked.text)
                    self.assertEqual(r_blocked.json()["code"], "AUTO_BRAKE_BLOCKED")

                    # Backward step is still permitted when blocked in front
                    r_back = await client.post(gw + "api/move", json={"preset": "backward"}, headers=hdr)
                    self.assertEqual(r_back.status_code, 200, r_back.text)
                    self.assertTrue(r_back.json()["ok"])

                    # 6. Action, head, TTS speak, and emergency stop
                    r_act = await client.post(gw + "api/action", json={"name": "EXCITED_B"}, headers=hdr)
                    self.assertEqual(r_act.status_code, 200, r_act.text)
                    self.assertTrue(r_act.json()["ok"])

                    for direction, pitch, yaw in (
                        ("up", -0.28, 0.0),
                        ("down", 0.22, 0.0),
                        ("left", 0.0, 0.45),
                        ("right", 0.0, -0.45),
                        ("center", 0.0, 0.0),
                    ):
                        with self.subTest(direction=direction):
                            r_head = await client.post(gw + "api/head", json={"direction": direction}, headers=hdr)
                            self.assertEqual(r_head.status_code, 200, r_head.text)
                            self.assertTrue(r_head.json()["ok"])
                            self.assertEqual(r_head.json()["result"]["state"], "completed")
                            self.assertEqual(sim.host.device.active_head, {"pitch": pitch, "yaw": yaw})

                    r_tts = await client.post(gw + "api/speak", json={"text": "Hello from Skydive!"}, headers=hdr)
                    self.assertEqual(r_tts.status_code, 200, r_tts.text)
                    self.assertTrue(any("Hello from Skydive!" in s["text"] for s in sim.host.audit.speeches))

                    r_stop = await client.post(gw + "api/stop", headers=hdr)
                    self.assertEqual(r_stop.status_code, 200)
                    self.assertTrue(r_stop.json()["ok"])

                    # 7. Lying posture returns clean POSTURE_NOT_READY error (409), never 500
                    sim.host.device.set_motion(posture="LYING")
                    await asyncio.sleep(0.25)
                    r_lying = await client.post(gw + "api/move", json={"preset": "turn_left"}, headers=hdr)
                    self.assertEqual(r_lying.status_code, 409, r_lying.text)
                    self.assertEqual(r_lying.json()["code"], "POSTURE_NOT_READY")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
