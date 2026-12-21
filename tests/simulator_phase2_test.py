"""Tests for Simulator Phase 2: 9080 gateway proxy, DataPace, teleop watchdogs/kinematics, scenarios, fixtures, and web_preview."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import struct
import sys
import unittest
import uuid
import wave

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "sdk" / "python"))

from simulator.mock_runtime import MockVppHost, SimHttpGateway, run_scenario  # noqa: E402
from simulator.mock_runtime.state import DEFAULT_JPEG  # noqa: E402
from simulator.web_preview import WebPreviewServer  # noqa: E402
from vbot_app_sdk import AppError, CallContext  # noqa: E402


async def _raw_http(host: str, port: int, method: str, target: str, body: bytes = b"", headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    reader, writer = await asyncio.open_connection(host, port)
    try:
        hdrs = [f"{method} {target} HTTP/1.1", f"Host: {host}:{port}", "Connection: close"]
        for k, v in (headers or {}).items():
            hdrs.append(f"{k}: {v}")
        if body:
            hdrs.append(f"Content-Length: {len(body)}")
        writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin1") + body)
        await writer.drain()
        raw = await asyncio.wait_for(reader.read(), timeout=5.0)
    finally:
        writer.close()
        await writer.wait_closed()
    head, _, resp_body = raw.partition(b"\r\n\r\n")
    lines = head.decode("latin1").split("\r\n")
    status = int(lines[0].split(" ", 2)[1])
    resp_headers = {}
    for line in lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            resp_headers[k.strip().lower()] = v.strip()
    return status, resp_headers, resp_body


class SimulatorPhase2Test(unittest.IsolatedAsyncioTestCase):
    async def test_http_service_state_tracks_probe_and_revocation(self):
        async with MockVppHost(app_dir=REPO_ROOT / "templates/device-web-app") as host:
            runtime = host.runtime
            service = runtime.services["web"]
            self.assertEqual((await runtime.service_state("web")).state, "preparing")
            with self.assertRaises(AppError) as error:
                await runtime.service_state("missing")
            self.assertEqual(error.exception.code, "SERVICE_NOT_FOUND")
            await runtime.ready()
            self.assertEqual((await runtime.service_state("web")).state, "ready")

            gateway = SimHttpGateway()
            route = gateway.register_route(host.app_id, "web", service.listen_host, service.listen_port)
            host.http_routes["web"] = route
            self.assertEqual((await runtime.service_state("web")).state, "preparing")
            self.assertFalse(await gateway.probe_route(route.base_path))
            self.assertEqual((await runtime.service_state("web")).state, "preparing")
            gateway.set_route_state(route.base_path, "registered")
            ready = await runtime.service_state("web")
            self.assertEqual((ready.state, ready.instance_id, ready.generation), ("ready", host.run_id, 1))
            await gateway.stop()
            self.assertFalse(await gateway.probe_route(route.base_path))
            self.assertEqual((await runtime.service_state("web")).state, "revoked")

    async def test_sim_http_gateway_prefix_stripping_probe_sse_and_404(self):
        # Minimal stdlib asyncio HTTP + SSE backend
        async def backend_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
            try:
                req = (await reader.readline()).decode("latin1")
                path = req.split(" ")[1]
                while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                    pass
                if path == "/":
                    b = b"<html>ok</html>"
                    writer.write(f"HTTP/1.1 200 OK\r\nContent-Length: {len(b)}\r\nConnection: close\r\n\r\n".encode() + b)
                elif path == "/api/status":
                    b = b'{"ok":true,"path":"/api/status"}'
                    writer.write(f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(b)}\r\nConnection: close\r\n\r\n".encode() + b)
                elif path == "/api/events":
                    writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nConnection: close\r\n\r\n")
                    writer.write(b"data: ping1\n\n")
                    await writer.drain()
                    await asyncio.sleep(0.02)
                    writer.write(b"data: ping2\n\n")
                else:
                    writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
            finally:
                writer.close()
                await writer.wait_closed()

        backend = await asyncio.start_server(backend_handler, "127.0.0.1", 0)
        b_port = backend.sockets[0].getsockname()[1]
        gw = await SimHttpGateway().start()
        try:
            route = gw.register_route("demo-app", "web", "127.0.0.1", b_port, state="pending")
            # Before probe, gateway returns 503
            st503, _, _ = await _raw_http("127.0.0.1", gw.port, "GET", "/apps/demo-app/web/")
            self.assertEqual(st503, 503)

            # Probe GET / transitions route to registered
            self.assertTrue(await gw.probe_route(route.base_path))
            self.assertEqual(route.state, "registered")

            # Missing trailing slash redirects 308 -> /apps/demo-app/web/
            st308, hdr308, _ = await _raw_http("127.0.0.1", gw.port, "GET", "/apps/demo-app/web")
            self.assertEqual(st308, 308)
            self.assertEqual(hdr308["location"], "/apps/demo-app/web/")

            # Prefix stripped cleanly for /api/status
            st200, _, body = await _raw_http("127.0.0.1", gw.port, "GET", "/apps/demo-app/web/api/status")
            self.assertEqual(st200, 200)
            self.assertEqual(json.loads(body)["path"], "/api/status")

            # SSE streaming works transparently through proxy
            st_sse, hdr_sse, sse_body = await _raw_http("127.0.0.1", gw.port, "GET", "/apps/demo-app/web/api/events")
            self.assertEqual(st_sse, 200)
            self.assertIn("text/event-stream", hdr_sse["content-type"])
            self.assertIn(b"data: ping1", sse_body)
            self.assertIn(b"data: ping2", sse_body)

            # Buggy root-absolute frontend path /api/status returns 404
            st404, _, body404 = await _raw_http("127.0.0.1", gw.port, "GET", "/api/status")
            self.assertEqual(st404, 404)
            self.assertIn(b"relative ./api/", body404)
        finally:
            await gw.stop()
            backend.close()
            await backend.wait_closed()

    async def test_stream_ticker_data_pace_quotas_and_source_fault(self):
        async with MockVppHost(
            capabilities={
                "device.data.v1", "device.streams.v1",
                "sensor.bms_state.v1", "perception.bev_map.v1", "perception.depth.v1",
            },
            stream_tick_hz=30.0,
            max_run_streams=2,
        ) as host:
            # Source fault injection triggers STALE_DATA on data.get
            host.device.inject_source_fault("sensor.bms_state.v1", "STALE_DATA")
            with self.assertRaises(AppError) as ferr:
                await host.robot.battery.get(CallContext.new())
            self.assertEqual(ferr.exception.code, "STALE_DATA")
            host.device.clear_source_fault("sensor.bms_state.v1")
            bat = await host.robot.battery.get(CallContext.new())
            self.assertIsNotNone(bat.value.soc_percent)

            # Periodic ticker delivers multiple frames paced by DataPace (max_hz=10)
            frames = 0
            async with host.robot.vision.open_bev_map(CallContext.new(), max_hz=10.0) as stream:
                async for frame in stream:
                    async with frame:
                        frames += 1
                    if frames >= 3:
                        break
            self.assertEqual(frames, 3)

            # Per-run stream quota (max_run_streams=2) blocks 3rd concurrent stream
            async with host.robot.vision.open_bev_map(CallContext.new()) as _s1:
                async with host.robot.vision.open_depth(CallContext.new()) as _s2:
                    with self.assertRaises(AppError) as qerr:
                        async with host.robot.vision.open_bev_map(CallContext.new()):
                            pass
                    self.assertEqual(qerr.exception.code, "RESOURCE_EXHAUSTED")

    async def test_teleop_watchdogs_and_2d_kinematics_bev_feedback(self):
        # Avoid debug-mode traceback collection in timing-sensitive IOCP tests.
        if sys.platform == "win32":
            asyncio.get_running_loop().set_debug(False)
        async with MockVppHost(
            capabilities={"robot.teleop.v1", "device.data.v1", "device.streams.v1", "navigation.odometry.v1", "perception.bev_map.v1"},
            teleop_zero_timeout_s=0.06,
            teleop_disconnect_timeout_s=0.18,
        ) as host:
            host.device.set_motion(posture="STANDING", motion="IDLE")
            async with host.robot.teleop.session(uuid.uuid4().hex, CallContext.new()) as teleop:
                # Drive forward briefly -> 2D kinematics advances odometry.x > 0
                await teleop.move_for(vx=0.8, duration_ms=140)
                odom = await host.robot.odometry.get(CallContext.new())
                self.assertGreater(odom.value.pose_position.x, 0.02)

                # Send a nonzero frame, then stop heartbeat -> 60ms auto-zero + 180ms disconnect watchdog
                await teleop.set(vx=0.5)
                if teleop._heartbeat:
                    teleop._heartbeat.cancel()
                await asyncio.sleep(0.26)
                st = await teleop.state()
                self.assertEqual(st["phase"], "ENDED")
                self.assertEqual(st["reason"], "disconnected")
                frames = host.audit.teleop_sessions[teleop.teleop_id]["frames"]
                self.assertTrue(any(f.get("auto_zero") for f in frames))

    async def test_scenario_replay_and_structured_audit_report(self):
        async with MockVppHost() as host:
            s1 = await run_scenario(host, REPO_ROOT / "simulator" / "scenarios" / "low_battery_and_interrupt.json", time_scale=0.05)
            self.assertEqual(len(s1), 5)
            bat = await host.robot.battery.get(CallContext.new())
            self.assertAlmostEqual(bat.value.soc_percent, 18.0)

            s2 = await run_scenario(host, REPO_ROOT / "simulator" / "scenarios" / "obstacle_approach_and_teleop_preempt.json", time_scale=0.05)
            self.assertEqual(len(s2), 6)
            self.assertIsNone(host.device.default_depth_calibration)
            self.assertEqual(host.device.default_depth_mm, 1200)

            report = host.build_report()
            self.assertEqual(report["app_id"], "sim-app")
            self.assertGreaterEqual(report["counts"]["timeline_events"], 11)

    async def test_web_preview_visual_debugger_endpoints_and_sse(self):
        async with MockVppHost() as host:
            ui = await WebPreviewServer(host, gateway_urls={"web": "http://127.0.0.1:9080/apps/demo/web/"}).start()
            try:
                # 1. Serve index HTML
                st, hdr, body = await _raw_http("127.0.0.1", ui.port, "GET", "/")
                self.assertEqual(st, 200)
                self.assertIn("text/html", hdr["content-type"])
                self.assertIn(b"VBOT VPP Studio", body)
                self.assertIn(b'<html lang="en">', body)
                for asset, mime in [("i18n.js", "text/javascript"), ("debugger.js", "text/javascript"),
                                    ("debugger.css", "text/css"),
                                    ("scene.js", "text/javascript")]:
                    self.assertIn(asset.encode(), body)
                    code, headers, data = await _raw_http("127.0.0.1", ui.port, "GET", "/" + asset)
                    self.assertEqual(code, 200)
                    self.assertIn(mime, headers["content-type"])
                    self.assertTrue(data)
                code, headers, data = await _raw_http("127.0.0.1", ui.port, "GET", "/babo.mesh")
                self.assertEqual(code, 200)
                self.assertEqual(headers["content-type"], "application/octet-stream")
                offset = 4 + int.from_bytes(data[:4], "little")
                parts = json.loads(data[4:offset])
                names = set()
                for part in parts:
                    if part["parent"] is not None:
                        self.assertIn(part["parent"], names)
                    names.add(part["name"])
                    offset += 9 * part["points"] + 6 * part["faces"]
                    offset += offset % 2
                self.assertEqual(offset, len(data))
                self.assertTrue({"head_pitch", "head_yaw", "FR_foot", "FL_foot", "RR_foot", "RL_foot"} <= names)
                code, _, _ = await _raw_http("127.0.0.1", ui.port, "GET", "/server.py")
                self.assertEqual(code, 404)

                # 2. Screen returns 204 initially, then JPEG bytes after screen.show_image
                st204, _, _ = await _raw_http("127.0.0.1", ui.port, "GET", "/api/screen/current")
                self.assertEqual(st204, 204)
                await host.robot.screen.show_image(DEFAULT_JPEG, duration_ms=3000)
                st_img, hdr_img, img_body = await _raw_http("127.0.0.1", ui.port, "GET", "/api/screen/current")
                self.assertEqual(st_img, 200)
                self.assertEqual(hdr_img["content-type"], "image/jpeg")
                self.assertEqual(img_body, DEFAULT_JPEG)

                # 3. Interactive POST /api/inject updates battery & depth calibration
                inj_body = json.dumps({"action": "battery", "soc_percent": 33.5}).encode("utf-8")
                st_inj, _, res_inj = await _raw_http("127.0.0.1", ui.port, "POST", "/api/inject", body=inj_body)
                self.assertEqual(st_inj, 200)
                self.assertAlmostEqual(json.loads(res_inj)["state"]["battery"]["soc_percent"], 33.5)

                # 4. BEV & Depth endpoints return structured data
                st_bev, _, bev_body = await _raw_http("127.0.0.1", ui.port, "GET", "/api/bev")
                self.assertEqual(st_bev, 200)
                self.assertEqual(json.loads(bev_body)["width"], 128)

                st_dep, _, dep_body = await _raw_http("127.0.0.1", ui.port, "GET", "/api/depth")
                self.assertEqual(st_dep, 200)
                self.assertEqual(json.loads(dep_body)["center_mm"], 1500)

                # 5. SSE /api/stream immediately delivers initial snapshot frame
                reader, writer = await asyncio.open_connection("127.0.0.1", ui.port)
                try:
                    writer.write(f"GET /api/stream HTTP/1.1\r\nHost: 127.0.0.1:{ui.port}\r\n\r\n".encode())
                    await writer.drain()
                    first_line = await asyncio.wait_for(reader.readline(), timeout=2.0)
                    self.assertIn(b"200 OK", first_line)
                    while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                        pass
                    ev_line = await asyncio.wait_for(reader.readline(), timeout=2.0)
                    self.assertTrue(ev_line.startswith(b"data: "))
                    ev_json = json.loads(ev_line[6:].decode("utf-8"))
                    self.assertEqual(ev_json["type"], "snapshot")
                    self.assertEqual(ev_json["state"]["obstacle_x_m"], 1.25)
                    self.assertEqual(ev_json["state"]["transport"], host.transport)
                    self.assertAlmostEqual(ev_json["state"]["battery"]["soc_percent"], 33.5)
                finally:
                    writer.close()
                    await writer.wait_closed()
            finally:
                await ui.stop()

    def test_phase2_fixtures_valid(self):
        fix = REPO_ROOT / "simulator" / "fixtures"
        with wave.open(str(fix / "sample_tone_16k.wav"), "rb") as wf:
            self.assertEqual(wf.getnchannels(), 1)
            self.assertEqual(wf.getframerate(), 16000)
            self.assertEqual(wf.getsampwidth(), 2)
            self.assertEqual(wf.getnframes(), 8000)

        gif = (fix / "sample_anim_multiframe.gif").read_bytes()
        self.assertTrue(gif.startswith(b"GIF89a"))
        self.assertIn(b"NETSCAPE2.0", gif)
        self.assertTrue(gif.endswith(b"\x3b"))

        h265 = (fix / "sample_h265_annexb.h265").read_bytes()
        self.assertIn(b"\x00\x00\x00\x01\x40", h265)  # VPS
        self.assertIn(b"\x00\x00\x00\x01\x42", h265)  # SPS
        self.assertIn(b"\x00\x00\x00\x01\x44", h265)  # PPS
        self.assertIn(b"\x00\x00\x00\x01\x26", h265)  # IDR


if __name__ == "__main__":
    unittest.main()
