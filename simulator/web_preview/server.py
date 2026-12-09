"""Pure-stdlib asyncio HTTP + SSE visual debugger server for MockVppHost."""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any

from simulator.mock_runtime.host import MockVppHost


class WebPreviewServer:
    """Serves the self-contained VPP simulator visual debugger UI on localhost.

    Endpoints:
    - GET /                   : Single-page visual debugger UI (zero external CDN)
    - GET /api/state          : Live hardware/sensor/audit snapshot JSON
    - GET /api/bev            : Current 128x128 BEV uint8 grid (base64) + geometry
    - GET /api/depth          : Current depth summary (center mm, calibration state)
    - GET /api/screen/current : Latest displayed image bytes (JPEG/PNG/GIF) or 204
    - GET /api/report         : Full structured audit report JSON
    - GET /api/stream         : Server-Sent Events (SSE) live state & timeline push
    - POST /api/inject        : Trigger virtual sensor/event/fault injections live
    """

    def __init__(
        self,
        host: MockVppHost,
        *,
        bind_host: str = "127.0.0.1",
        port: int = 0,
        gateway_urls: dict[str, str] | None = None,
    ) -> None:
        self.vpp_host = host
        self.bind_host = bind_host
        self._requested_port = port
        self.port: int = 0
        self.gateway_urls: dict[str, str] = dict(gateway_urls or {})
        self._server: asyncio.AbstractServer | None = None
        self._sse_queues: set[asyncio.Queue[dict[str, Any]]] = set()
        self._html_bytes: bytes = (Path(__file__).resolve().parent / "index.html").read_bytes()
        self._default_depth_cal_backup = host.device.default_depth_calibration

    @property
    def url(self) -> str:
        return f"http://{self.bind_host}:{self.port}/"

    def _on_audit_event(self, ev: dict[str, Any]) -> None:
        for q in list(self._sse_queues):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(ev)
            except asyncio.QueueFull:
                pass

    async def start(self) -> "WebPreviewServer":
        self.vpp_host.audit.register_listener(self._on_audit_event)
        self._server = await asyncio.start_server(
            self._handle_client, self.bind_host, self._requested_port
        )
        self.port = int(self._server.sockets[0].getsockname()[1])
        return self

    async def stop(self) -> None:
        self.vpp_host.audit.unregister_listener(self._on_audit_event)
        for q in list(self._sse_queues):
            try:
                q.put_nowait({"__stop__": True})
            except asyncio.QueueFull:
                pass
        if self._server is not None:
            self._server.close()
            try:
                await self._server.wait_closed()
            except OSError:
                pass
            self._server = None

    def _handle_inject(self, payload: dict[str, Any]) -> dict[str, Any]:
        dev = self.vpp_host.device
        audit = self.vpp_host.audit
        action = str(payload.get("action", ""))
        if action == "battery":
            soc = float(payload.get("soc_percent", 80.0))
            charge_state = str(payload.get("charge_state", "IDLE"))
            dev.set_battery(soc_percent=soc, charge_state=charge_state)
            audit.record_event("inject", f"Battery -> {soc:.1f}% ({charge_state})")
        elif action == "posture":
            posture = str(payload.get("posture", "STANDING"))
            dev.set_motion(posture=posture, motion="IDLE")
            audit.record_event("inject", f"Posture -> {posture}")
        elif action == "touch":
            dev.emit_touch()
            audit.record_event("inject", "Head touch event emitted")
        elif action == "button":
            btn = str(payload.get("button", "SHORT_PRESS"))
            dev.emit_button(btn)
            audit.record_event("inject", f"Remote button: {btn}")
        elif action == "wakeup":
            word = str(payload.get("word", "小维"))
            doa = int(payload.get("doa_angle", 45))
            dev.emit_speech_wakeup(word=word, doa_angle=doa)
            audit.record_event("inject", f"Speech wakeup '{word}' (doa={doa}°)")
        elif action == "asr":
            text = str(payload.get("text", "你好"))
            dev.emit_speech_asr(text=text)
            audit.record_event("inject", f"ASR: {text}")
        elif action == "pose":
            dev.emit_pose()
            audit.record_event("inject", "Human pose event emitted")
        elif action == "input_interrupt":
            ep = dev.trigger_input_interrupt()
            audit.record_event("inject", f"Input interrupt -> {ep}")
        elif action == "audio_preempt":
            reason = str(payload.get("reason", "focus_lost"))
            dev.preempt_audio_focus(reason)
            audit.record_event("inject", f"Audio focus preempted ({reason})")
        elif action == "screen_cover":
            covered = bool(payload.get("covered", not dev.screen_covered))
            dev.set_screen_covered(covered)
            audit.record_event("inject", f"Screen covered -> {covered}")
        elif action == "teleop_preempt":
            reason = str(payload.get("reason", "manual_override"))
            dev.preempt_teleop(reason)
            audit.record_event("inject", f"Teleop preempted ({reason})")
        elif action == "depth_calib":
            enabled = bool(payload.get("enabled", dev.default_depth_calibration is None))
            dev.set_depth_calibration(self._default_depth_cal_backup if enabled else None)
            audit.record_event("inject", f"Depth calibration -> {'enabled' if enabled else 'None (degraded)'}")
        elif action == "depth_distance":
            mm = int(payload.get("distance_mm", 1500))
            dev.set_depth_distance_mm(mm)
            audit.record_event("inject", f"Depth center -> {mm} mm")
        elif action == "bev_obstacle":
            x_m = float(payload.get("x_m", 1.25))
            y_m = float(payload.get("y_m", 0.05))
            h_m = float(payload.get("height_m", 0.345))
            dev.set_bev_obstacle(x_m, y_m, height_m=h_m)
            audit.record_event("inject", f"BEV obstacle -> ({x_m:.2f}, {y_m:.2f}) h={h_m:.2f}m")
        elif action == "source_fault":
            cap = str(payload.get("capability", ""))
            code = payload.get("code")
            if code:
                dev.inject_source_fault(cap, str(code))
                audit.record_event("inject", f"Source fault {cap} -> {code}")
            else:
                dev.clear_source_fault(cap)
                audit.record_event("inject", f"Source fault cleared: {cap}")
        else:
            return {"ok": False, "error": f"unknown inject action: {action}"}
        return {"ok": True, "action": action, "state": self._full_state()}

    def _full_state(self) -> dict[str, Any]:
        snap = self.vpp_host.ui_snapshot()
        snap["gateway_urls"] = dict(self.gateway_urls)
        return snap

    async def _send(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        body: bytes,
        content_type: str = "application/json; charset=utf-8",
    ) -> None:
        hdr = (
            f"HTTP/1.1 {status} {reason}\r\n"
            f"Content-Type: {content_type}\r\n"
            f"Content-Length: {len(body)}\r\n"
            f"Cache-Control: no-store\r\n"
            f"Connection: close\r\n\r\n"
        ).encode("latin1")
        writer.write(hdr + body)
        await writer.drain()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=10.0)
            if not line:
                return
            parts = line.decode("latin1", errors="replace").strip().split(" ", 2)
            if len(parts) < 3:
                await self._send(writer, 400, "Bad Request", b'{"error":"bad request"}')
                return
            method, target, _ = parts
            path = target.partition("?")[0]

            content_len = 0
            while True:
                h = await asyncio.wait_for(reader.readline(), timeout=10.0)
                if h in (b"\r\n", b"\n", b""):
                    break
                hs = h.decode("latin1", errors="replace").strip()
                if hs.lower().startswith("content-length:"):
                    val = hs.split(":", 1)[1].strip()
                    if val.isdigit():
                        content_len = int(val)
            body = await asyncio.wait_for(reader.readexactly(content_len), timeout=10.0) if content_len > 0 else b""

            if method == "GET" and path in ("/", "/index.html"):
                await self._send(writer, 200, "OK", self._html_bytes, "text/html; charset=utf-8")
                return
            if method == "GET" and path == "/api/state":
                await self._send(writer, 200, "OK", json.dumps(self._full_state(), ensure_ascii=False).encode("utf-8"))
                return
            if method == "GET" and path == "/api/report":
                await self._send(writer, 200, "OK", json.dumps(self.vpp_host.build_report(), ensure_ascii=False).encode("utf-8"))
                return
            if method == "GET" and path == "/api/bev":
                payload = {
                    "width": 128,
                    "height": 128,
                    "resolution_m": 0.1,
                    "x_min_m": -6.4,
                    "y_min_m": -6.4,
                    "z_resolution_m": 0.01,
                    "grid_b64": base64.b64encode(self.vpp_host.device.default_bev_map).decode("ascii"),
                }
                await self._send(writer, 200, "OK", json.dumps(payload).encode("utf-8"))
                return
            if method == "GET" and path == "/api/depth":
                dev = self.vpp_host.device
                payload = {
                    "width": 640,
                    "height": 480,
                    "unit": "mm",
                    "center_mm": dev.default_depth_mm,
                    "calibrated": dev.default_depth_calibration is not None,
                }
                await self._send(writer, 200, "OK", json.dumps(payload).encode("utf-8"))
                return
            if method == "GET" and path == "/api/screen/current":
                cur = self.vpp_host.device.current_screen_image
                if cur is None:
                    await self._send(writer, 204, "No Content", b"", "application/octet-stream")
                else:
                    await self._send(writer, 200, "OK", cur[0], cur[1])
                return
            if method == "POST" and path == "/api/inject":
                req = json.loads(body.decode("utf-8")) if body else {}
                res = self._handle_inject(req)
                code = 200 if res.get("ok") else 400
                await self._send(writer, code, "OK" if code == 200 else "Bad Request", json.dumps(res, ensure_ascii=False).encode("utf-8"))
                return
            if method == "GET" and path == "/api/stream":
                writer.write(
                    b"HTTP/1.1 200 OK\r\n"
                    b"Content-Type: text/event-stream; charset=utf-8\r\n"
                    b"Cache-Control: no-cache\r\n"
                    b"Connection: keep-alive\r\n\r\n"
                )
                await writer.drain()
                q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
                self._sse_queues.add(q)
                try:
                    init_msg = json.dumps({"type": "snapshot", "state": self._full_state()}, ensure_ascii=False)
                    writer.write(f"data: {init_msg}\n\n".encode("utf-8"))
                    await writer.drain()
                    while True:
                        try:
                            ev = await asyncio.wait_for(q.get(), timeout=1.0)
                        except asyncio.TimeoutError:
                            hb = json.dumps({"type": "snapshot", "state": self._full_state()}, ensure_ascii=False)
                            writer.write(f"data: {hb}\n\n".encode("utf-8"))
                            await writer.drain()
                            continue
                        if ev.get("__stop__"):
                            break
                        msg = json.dumps({"type": "event", "event": ev, "state": self._full_state()}, ensure_ascii=False)
                        writer.write(f"data: {msg}\n\n".encode("utf-8"))
                        await writer.drain()
                except (ConnectionError, OSError):
                    pass
                finally:
                    self._sse_queues.discard(q)
                return

            await self._send(writer, 404, "Not Found", b'{"error":"not found"}')
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError, json.JSONDecodeError):
            pass
        finally:
            if not writer.is_closing():
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
