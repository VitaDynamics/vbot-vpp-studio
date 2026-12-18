"""Background perception, 30 fps H.265 fMP4 video hub, and telemetry collector."""
from __future__ import annotations

import asyncio
import base64
from collections import deque
import math
import struct
import time
from typing import Any, AsyncIterator

from vbot_app_sdk import AppError, CallContext, Runtime
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.models import Camera

from hevc_fmp4 import (
    TIMESCALE,
    HevcSpsInfo,
    build_init_segment,
    build_media_segment,
    extract_hevc_access_unit,
    parse_hevc_sps,
)


class PerceptionHub:
    """Collects 30 fps H.265 video, 2D detections, BEV grid, depth clearance, and robot telemetry."""

    def __init__(self, runtime: Runtime, robot: Robot) -> None:
        self.runtime = runtime
        self.robot = robot
        self._tasks: list[asyncio.Task[Any]] = []
        self._stop_event = asyncio.Event()

        self.battery_soc: float | None = None
        self.battery_charging: bool | None = None
        self.posture: str = "UNKNOWN"
        self.standing: bool = False
        self.odometry: dict[str, float] = {"x": 0.0, "y": 0.0, "yaw_deg": 0.0}

        self.detections: list[dict[str, Any]] = []
        self.det_frame_size: tuple[int, int] = (1280, 720)

        self.bev_front_min_m: float | None = None
        self.bev_front_occupied: int = 0
        self.bev_grid_b64: str | None = None
        self.bev_size: tuple[int, int] = (0, 0)

        self.depth_front_min_m: float | None = None
        self.depth_center_m: float | None = None

        # Live H.265 -> fMP4 state
        self._vps: bytes | None = None
        self._sps: bytes | None = None
        self._pps: bytes | None = None
        self._sps_info: HevcSpsInfo | None = None
        self._init_segment: bytes = b""
        self._video_ready = asyncio.Event()
        self._gop: list[tuple[list[bytes], bool, int]] = []
        self._video_subscribers: set[asyncio.Queue[tuple[list[bytes], bool, int]]] = set()
        self._frame_times: deque[float] = deque(maxlen=90)
        self._last_frame_mono: float = 0.0
        self.video_frames: int = 0
        self.video_fps: float = 0.0
        self.video_codec: str = "hvc1.1.6.L93.90"
        self.video_resolution: list[int] = [0, 0]

        # On-demand JPEG snapshot (manual capture or non-HEVC browser fallback)
        self._last_jpeg: bytes = b""
        self._last_jpeg_ts: float = 0.0
        self._jpeg_seq: int = 0
        self._jpeg_lock = asyncio.Lock()

        self.sensor_status: dict[str, str] = {
            "h265": "connecting",
            "detections": "unavailable",
            "bev": "unavailable",
            "depth": "unavailable",
        }

    @property
    def front_clearance_m(self) -> float | None:
        """Conservative minimum front clearance combining depth and BEV (if available)."""
        candidates = [v for v in (self.depth_front_min_m, self.bev_front_min_m) if v is not None]
        return round(min(candidates), 2) if candidates else None

    @property
    def last_jpeg(self) -> bytes:
        return self._last_jpeg

    @property
    def jpeg_seq(self) -> int:
        return self._jpeg_seq

    def start(self) -> None:
        self._tasks = [
            asyncio.create_task(self._watch_h265(), name="skydive-h265"),
            asyncio.create_task(self._watch_battery(), name="skydive-battery"),
            asyncio.create_task(self._watch_motion(), name="skydive-motion"),
            asyncio.create_task(self._watch_odometry(), name="skydive-odometry"),
            asyncio.create_task(self._watch_detections(), name="skydive-detections"),
            asyncio.create_task(self._watch_bev(), name="skydive-bev"),
            asyncio.create_task(self._watch_depth(), name="skydive-depth"),
        ]

    async def stop(self) -> None:
        self._stop_event.set()
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def iter_fmp4_stream(self) -> AsyncIterator[bytes]:
        """Yield an fMP4 init segment followed by low-latency single-frame moof+mdat segments."""
        if not self._video_ready.is_set():
            try:
                await asyncio.wait_for(self._video_ready.wait(), timeout=4.0)
            except asyncio.TimeoutError:
                return

        init = self._init_segment
        if not init:
            return
        yield init

        queue: asyncio.Queue[tuple[list[bytes], bool, int]] = asyncio.Queue(maxsize=45)
        # Seed with current GOP starting from the latest IDR keyframe so playback begins immediately
        gop_snapshot = list(self._gop)
        self._video_subscribers.add(queue)
        seq = 1
        dts = 0
        started = False
        try:
            for vcl_nals, is_key, dur in gop_snapshot:
                if not started and not is_key:
                    continue
                started = True
                chunk = build_media_segment(vcl_nals, seq=seq, decode_time=dts, duration=dur, is_keyframe=is_key)
                if chunk:
                    yield chunk
                    seq += 1
                    dts += dur

            while not self._stop_event.is_set():
                try:
                    vcl_nals, is_key, dur = await asyncio.wait_for(queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    continue
                if not started:
                    if not is_key:
                        continue
                    started = True
                chunk = build_media_segment(vcl_nals, seq=seq, decode_time=dts, duration=dur, is_keyframe=is_key)
                if chunk:
                    yield chunk
                    seq += 1
                    dts += dur
        finally:
            self._video_subscribers.discard(queue)

    async def _watch_h265(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.camera.open_video(
                    CallContext.new(), camera=Camera.LEFT, profile="quarter"
                ) as stream:
                    self.sensor_status["h265"] = "ok"
                    async for frame in stream:
                        async with frame:
                            raw = frame.copy()
                        self._ingest_h265_frame(raw)
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError as exc:
                self.sensor_status["h265"] = exc.code
                await asyncio.sleep(1.5)
            except Exception:
                self.sensor_status["h265"] = "reconnecting"
                await asyncio.sleep(1.5)

    def _ingest_h265_frame(self, raw: bytes) -> None:
        vps, sps, pps, vcl_nals, is_key = extract_hevc_access_unit(raw)
        params_changed = False
        if vps is not None and vps != self._vps:
            self._vps = vps
            params_changed = True
        if sps is not None and sps != self._sps:
            self._sps = sps
            self._sps_info = parse_hevc_sps(sps)
            self.video_codec = self._sps_info.codec_string
            self.video_resolution = [self._sps_info.width, self._sps_info.height]
            params_changed = True
        if pps is not None and pps != self._pps:
            self._pps = pps
            params_changed = True

        if params_changed and self._vps and self._sps and self._pps and self._sps_info:
            self._init_segment = build_init_segment(self._sps_info, self._vps, self._sps, self._pps)
            self._video_ready.set()

        if not vcl_nals or not self._init_segment:
            return

        now = time.monotonic()
        dt = now - self._last_frame_mono if self._last_frame_mono > 0 else (1.0 / 30.0)
        self._last_frame_mono = now
        # Clamp per-frame duration to sane 5..60 fps range in 90 kHz ticks
        dur_ticks = max(1500, min(18000, int(round(dt * TIMESCALE))))

        self.video_frames += 1
        self._frame_times.append(now)
        while len(self._frame_times) > 2 and (now - self._frame_times[0]) > 1.5:
            self._frame_times.popleft()
        if len(self._frame_times) >= 2:
            span = self._frame_times[-1] - self._frame_times[0]
            if span > 0.05:
                self.video_fps = round((len(self._frame_times) - 1) / span, 1)

        item = (vcl_nals, is_key, dur_ticks)
        if is_key:
            self._gop = [item]
        elif self._gop and len(self._gop) < 120:
            self._gop.append(item)

        for q in list(self._video_subscribers):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(item)
            except asyncio.QueueFull:
                pass

    async def capture_snapshot(self, *, force: bool = False) -> dict[str, Any]:
        """On-demand JPEG capture (manual HD snapshot or fallback for browsers without HEVC MSE)."""
        async with self._jpeg_lock:
            now = time.monotonic()
            elapsed = now - self._last_jpeg_ts
            if not force and elapsed < 1.15 and self._last_jpeg:
                return {"ok": True, "cached": True, "seq": self._jpeg_seq, "bytes": len(self._last_jpeg)}
            if elapsed < 1.05 and self._last_jpeg:
                await asyncio.sleep(1.05 - elapsed)
            try:
                img = await self.robot.camera.capture_jpeg(
                    CallContext.new(), width=960, height=540, quality=80, timeout_ms=2000
                )
                self._last_jpeg = bytes(img.payload)
                self._last_jpeg_ts = time.monotonic()
                self._jpeg_seq += 1
                return {"ok": True, "cached": False, "seq": self._jpeg_seq, "bytes": len(self._last_jpeg)}
            except AppError as exc:
                if exc.code == "RATE_LIMITED" and self._last_jpeg:
                    return {"ok": True, "cached": True, "seq": self._jpeg_seq, "bytes": len(self._last_jpeg)}
                return {"ok": False, "code": exc.code, "message": str(exc)}

    async def _watch_battery(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.battery.watch(CallContext.new(), max_hz=1.0) as stream:
                    async for sample in stream:
                        val = sample.value
                        self.battery_soc = round(float(val.soc_percent), 1) if val.soc_percent is not None else None
                        charge = getattr(val, "charge_state", None)
                        self.battery_charging = str(charge).upper().endswith("CHARGING") if charge else None
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError:
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(2.0)

    async def _watch_motion(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.motion.state.watch(CallContext.new(), max_hz=5.0) as stream:
                    async for sample in stream:
                        val = sample.value
                        posture_comp = getattr(val, "posture", None)
                        posture_state = getattr(posture_comp, "value", None) if posture_comp else None
                        p_enum = getattr(posture_state, "posture", None) if posture_state else None
                        raw = getattr(p_enum, "value", str(p_enum or "UNKNOWN"))
                        self.posture = str(raw).split(".")[-1].upper()
                        self.standing = self.posture in ("STAND", "STANDING", "WALK", "WALKING")
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError:
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(2.0)

    async def _watch_odometry(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.odometry.watch(CallContext.new(), max_hz=5.0) as stream:
                    async for sample in stream:
                        val = sample.value
                        pos = getattr(val, "pose_position", None)
                        ori = getattr(val, "pose_orientation", None)
                        if pos is not None:
                            self.odometry["x"] = round(float(getattr(pos, "x", 0.0) or 0.0), 2)
                            self.odometry["y"] = round(float(getattr(pos, "y", 0.0) or 0.0), 2)
                        if ori is not None:
                            w = float(getattr(ori, "w", 1.0) or 1.0)
                            x = float(getattr(ori, "x", 0.0) or 0.0)
                            y = float(getattr(ori, "y", 0.0) or 0.0)
                            z = float(getattr(ori, "z", 0.0) or 0.0)
                            yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
                            self.odometry["yaw_deg"] = round(math.degrees(yaw), 1)
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError as exc:
                if exc.code in ("CAPABILITY_NOT_DECLARED", "CAPABILITY_UNAVAILABLE"):
                    return
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(2.0)

    async def _watch_detections(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.vision.detections.watch(CallContext.new(), max_hz=10.0) as stream:
                    self.sensor_status["detections"] = "ok"
                    async for sample in stream:
                        val = sample.value
                        fw = int(val.frame_width or 1280)
                        fh = int(val.frame_height or 720)
                        self.det_frame_size = (fw, fh)
                        items: list[dict[str, Any]] = []
                        for det in val.detections or ():
                            bbox = det.bbox
                            if bbox is None:
                                continue
                            cx = float(bbox.center_x or 0.0) / max(fw, 1)
                            cy = float(bbox.center_y or 0.0) / max(fh, 1)
                            bw = float(bbox.width or 0.0) / max(fw, 1)
                            bh = float(bbox.height or 0.0) / max(fh, 1)
                            items.append({
                                "label": str(det.class_id or "object"),
                                "score": round(float(det.score or 0.0), 2),
                                "cx": round(cx, 3),
                                "cy": round(cy, 3),
                                "w": round(bw, 3),
                                "h": round(bh, 3),
                            })
                        self.detections = items[:12]
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError as exc:
                self.sensor_status["detections"] = exc.code
                if exc.code in ("CAPABILITY_NOT_DECLARED", "CAPABILITY_UNAVAILABLE"):
                    return
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(2.0)

    async def _watch_bev(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.vision.open_bev_map(CallContext.new(), max_hz=5.0) as stream:
                    self.sensor_status["bev"] = "ok"
                    async for frame in stream:
                        async with frame as bev:
                            self._process_bev(bev)
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError as exc:
                self.sensor_status["bev"] = exc.code
                if exc.code in ("CAPABILITY_NOT_DECLARED", "CAPABILITY_UNAVAILABLE"):
                    return
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(2.0)

    def _process_bev(self, bev: Any) -> None:
        width, height = int(bev.width), int(bev.height)
        if width <= 0 or height <= 0:
            return
        buf = bev.payload
        ds = 32
        step_x = max(1, height // ds)
        step_y = max(1, width // ds)
        grid = bytearray(ds * ds)

        min_front: float | None = None
        occupied = 0
        res = float(bev.resolution_m)
        x_min = float(bev.x_min_m)
        y_min = float(bev.y_min_m)
        z_min = float(bev.z_min_m)
        z_res = float(bev.z_resolution_m)

        for r in range(0, height, step_x):
            x_m = x_min + (r + 0.5) * res
            row_off = r * width
            gr = min(ds - 1, r // step_x)
            for c in range(0, width, step_y):
                level = buf[row_off + c]
                if level <= 0:
                    continue
                gc = min(ds - 1, c // step_y)
                if level > grid[gr * ds + gc]:
                    grid[gr * ds + gc] = level
                y_m = y_min + (c + 0.5) * res
                z_m = z_min + (level - 0.5) * z_res
                if 0.15 <= x_m <= 2.5 and abs(y_m) <= 0.45 and z_m >= 0.08:
                    occupied += 1
                    dist = math.hypot(x_m, y_m)
                    if min_front is None or dist < min_front:
                        min_front = dist

        self.bev_front_occupied = occupied
        self.bev_front_min_m = round(min_front, 2) if min_front is not None else None
        self.bev_grid_b64 = base64.b64encode(bytes(grid)).decode("ascii")
        self.bev_size = (ds, ds)

    async def _watch_depth(self) -> None:
        while not self._stop_event.is_set():
            try:
                async with self.robot.vision.open_depth(CallContext.new(), max_hz=5.0) as stream:
                    self.sensor_status["depth"] = "ok"
                    async for frame in stream:
                        async with frame as depth:
                            self._process_depth(depth)
                        if self._stop_event.is_set():
                            return
            except asyncio.CancelledError:
                raise
            except AppError as exc:
                self.sensor_status["depth"] = exc.code
                if exc.code in ("CAPABILITY_NOT_DECLARED", "CAPABILITY_UNAVAILABLE"):
                    return
                await asyncio.sleep(2.0)
            except Exception:
                await asyncio.sleep(2.0)

    def _process_depth(self, depth: Any) -> None:
        width, height = int(depth.width), int(depth.height)
        if width <= 0 or height <= 0:
            return
        payload = depth.payload
        cu, cv = width // 2, height // 2
        center_mm = struct.unpack_from("<H", payload, (cv * width + cu) * 2)[0]
        self.depth_center_m = round(center_mm / 1000.0, 2) if center_mm > 0 else None

        u0, u1 = int(width * 0.30), int(width * 0.70)
        v0, v1 = int(height * 0.30), int(height * 0.70)
        stride_u = max(1, (u1 - u0) // 16)
        stride_v = max(1, (v1 - v0) // 12)
        min_mm: int | None = None
        for v in range(v0, v1, stride_v):
            row_base = v * width
            for u in range(u0, u1, stride_u):
                d = struct.unpack_from("<H", payload, (row_base + u) * 2)[0]
                if 120 <= d <= 5000:
                    if min_mm is None or d < min_mm:
                        min_mm = d
        self.depth_front_min_m = round(min_mm / 1000.0, 2) if min_mm is not None else None

    def snapshot_dict(self) -> dict[str, Any]:
        return {
            "battery_soc": self.battery_soc,
            "battery_charging": self.battery_charging,
            "posture": self.posture,
            "standing": self.standing,
            "odometry": dict(self.odometry),
            "detections": list(self.detections),
            "det_frame_size": list(self.det_frame_size),
            "front_clearance_m": self.front_clearance_m,
            "bev_front_min_m": self.bev_front_min_m,
            "bev_front_occupied": self.bev_front_occupied,
            "bev_grid_b64": self.bev_grid_b64,
            "bev_size": list(self.bev_size),
            "depth_front_min_m": self.depth_front_min_m,
            "depth_center_m": self.depth_center_m,
            "video": {
                "ready": bool(self._init_segment),
                "codec": self.video_codec,
                "fps": self.video_fps,
                "frames": self.video_frames,
                "resolution": list(self.video_resolution),
            },
            "jpeg_seq": self._jpeg_seq,
            "sensors": dict(self.sensor_status),
        }
