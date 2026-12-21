"""Protocol-faithful local VPP Mock Host speaking the real vbot_app_sdk IPC stack."""
from __future__ import annotations

import array
import asyncio
import base64
from dataclasses import dataclass
import hashlib
import json
import math
import os
import secrets
from pathlib import Path
import socket
import struct
import sys
import tempfile
import time
from typing import Any
import uuid
import wave

from .gateway import GatewayRoute
from .state import AuditLog, DataPace, VirtualDeviceState, now_ns, wall_ns

_VPD2_HEADER = struct.Struct("!4sIIII16sQQII")
_VPCM_HEADER = struct.Struct("!4sQI")
_ALL_KNOWN_CAPS: set[str] | None = None


def _load_known_caps() -> tuple[dict[str, dict[str, Any]], set[str]]:
    repo_root = Path(__file__).resolve().parents[2]
    cap_file = repo_root / "catalog" / "capabilities.json"
    if cap_file.exists():
        data = json.loads(cap_file.read_text(encoding="utf-8"))
        by_id = {item["id"]: item for item in data["capabilities"]}
        return by_id, set(by_id.keys())
    return {}, set()


class _SimError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False, **extra: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.extra = extra

    def payload(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            **{k: v for k, v in self.extra.items() if v is not None},
        }


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class MockVppHost:
    """In-process local simulator speaking the exact vbot_app_sdk IPC & binary protocols.

    Usage:
        async with MockVppHost(app_dir="templates/agent-mcp-app") as host:
            caps = await host.robot.capabilities(CallContext.new())
            host.device.set_battery(soc_percent=42.0)
            bat = await host.robot.battery.get(CallContext.new())
    """

    def __init__(
        self,
        *,
        app_dir: str | Path | None = None,
        manifest: dict[str, Any] | None = None,
        capabilities: set[str] | list[str] | None = None,
        enforce_capabilities: bool = True,
        network_effective: bool = True,
        file_playback_speed: float = 1.0,
        stream_tick_hz: float = 0.0,
        teleop_zero_timeout_s: float = 0.2,
        teleop_disconnect_timeout_s: float = 1.0,
        teleop_idle_release_s: float = 30.0,
        max_run_streams: int = 4,
        max_run_subscriptions: int = 8,
        transport: str | None = None,
    ) -> None:
        self._by_id, self._all_caps = _load_known_caps()
        self.app_dir = Path(app_dir).resolve() if app_dir else None
        if manifest is None and self.app_dir is not None and (self.app_dir / "manifest.json").exists():
            manifest = json.loads((self.app_dir / "manifest.json").read_text(encoding="utf-8"))
        self.manifest = manifest or {}

        if capabilities is not None:
            self.declared_capabilities = set(capabilities)
        elif self.manifest:
            compat = self.manifest.get("compatibility", {})
            self.declared_capabilities = set(compat.get("required_capabilities", [])) | set(
                compat.get("optional_capabilities", [])
            )
        else:
            self.declared_capabilities = set(self._all_caps)

        self.enforce_capabilities = enforce_capabilities
        self.network_effective = network_effective
        self.file_playback_speed = file_playback_speed
        self.stream_tick_hz = float(stream_tick_hz)
        self.teleop_zero_timeout_s = float(teleop_zero_timeout_s)
        self.teleop_disconnect_timeout_s = float(teleop_disconnect_timeout_s)
        self.teleop_idle_release_s = float(teleop_idle_release_s)
        self.max_run_streams = int(max_run_streams)
        self.max_run_subscriptions = int(max_run_subscriptions)
        self.resource_profile: str = str(self.manifest.get("limits", {}).get("resource_profile", ""))

        self.app_id: str = self.manifest.get("app_id", "sim-app")
        self.app_version: str = self.manifest.get("version", "1.0.0")
        self.installation_id: str = uuid.uuid4().hex
        self.run_id: str = uuid.uuid4().hex
        self.credential: str = uuid.uuid4().hex + uuid.uuid4().hex

        self.device = VirtualDeviceState()
        self.audit = AuditLog()
        self.assertions_passed = 0
        if self.resource_profile == "device-state-small-v1" and (
            "camera.jpeg.v1" in self.declared_capabilities
            or "perception.depth.v1" in self.declared_capabilities
            or any(".video.h265" in c for c in self.declared_capabilities)
        ):
            self.audit.warnings.append(
                "limits.resource_profile='device-state-small-v1' (2 MiB/s quota) is undersized for JPEG/H.265/depth; use 'perception-small-v1'"
            )

        self._tmp: tempfile.TemporaryDirectory | None = None
        self.work_dir: Path | None = None
        self.data_dir: Path | None = None
        self.temp_dir: Path | None = None
        self.resources_dir: Path | None = None
        self.runtime = None
        self.robot = None
        self.http_routes: dict[str, GatewayRoute] = {}

        self._requested_transport = transport or os.environ.get("VPP_SIM_TRANSPORT")
        self.transport = self._requested_transport or ("tcp" if os.name == "nt" else "unix")
        if self.transport not in ("tcp", "unix") or (os.name == "nt" and self.transport == "unix"):
            raise ValueError("Unsupported simulator transport: " + self.transport)
        self._servers: list[asyncio.AbstractServer] = []
        self._stopping = False
        self._bg_tasks: set[asyncio.Task] = set()

        # Runtime state registries
        self._operations: dict[str, dict[str, Any]] = {}
        self._cancelled_tasks: set[str] = set()
        self._watched_tasks: set[str] = set()
        self._pcm_sessions: dict[str, dict[str, Any]] = {}
        self._file_playbacks: dict[str, dict[str, Any]] = {}
        self._active_file_playback_id: str | None = None
        self._media_focus_generation: int = 0
        self._staged_images: dict[tuple[str, int], bytes] = {}
        self._staged_playlists: dict[str, list[dict[str, Any]]] = {}
        self._screen_contents: dict[str, dict[str, Any]] = {}
        self._active_screen_id: str | None = None
        self._screen_generation: int = 0
        self._preview_slides: list[bytes | dict[str, Any]] = []
        self._video_playbacks: dict[str, dict[str, Any]] = {}
        self._active_video_id: str | None = None
        self._teleop_sessions: dict[str, dict[str, Any]] = {}

        # Data & stream state
        self._event_epoch: int = 0
        self._event_channels: dict[int, dict[str, Any]] = {}
        self._subscriptions: dict[str, dict[str, Any]] = {}
        self._power_heartbeat: asyncio.Task | None = None
        self._binary_streams: dict[str, dict[str, Any]] = {}
        self._telemetry: dict[str, dict[str, Any]] = {}
        self._last_jpeg_at: float = 0.0

        self.device._audio_focus_listeners.append(self._on_audio_focus_preempted)
        self.device._screen_cover_listeners.append(self._on_screen_cover_changed)
        self.device._teleop_preempt_listeners.append(self._on_teleop_preempted)

    def _spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return task

    def _require_cap(self, cap_id: str) -> None:
        if not self.enforce_capabilities:
            return
        if cap_id not in self.declared_capabilities:
            raise _SimError(
                "CAPABILITY_NOT_DECLARED",
                f"capability {cap_id} is not declared in manifest",
                capability=cap_id,
            )

    def _resolve_app_path(self, path_str: str) -> Path:
        if path_str.startswith("/app/"):
            rel = path_str[len("/app/"):]
            if self.app_dir is not None:
                return self.app_dir / rel
            if rel.startswith("resources/") and self.resources_dir is not None:
                return self.resources_dir / rel[len("resources/"):]
        if path_str.startswith("/data/") and self.data_dir is not None:
            return self.data_dir / path_str[len("/data/"):]
        return Path(path_str)

    def _resolve_usb_file(self, ref: dict[str, Any]) -> Path:
        if self.device.usb_root is None or ref.get("generation") != self.device.usb_generation:
            raise _SimError("SOURCE_GONE", "USB volume is absent or generation changed")
        rel = str(ref.get("path", "")).lstrip("/")
        target = (self.device.usb_root / rel).resolve()
        if not target.is_relative_to(self.device.usb_root) or not target.is_file() or target.is_symlink():
            raise _SimError("SOURCE_GONE", "USB file does not exist")
        st = target.stat()
        expected_ver = f"{st.st_size}:{st.st_mtime_ns}"
        if ref.get("version") and ref["version"] != expected_ver:
            raise _SimError("SOURCE_CHANGED", "USB file changed since reference was created")
        return target

    def _resolve_media_source(self, source: dict[str, Any], *, allow_bytes: bool = False, content_id: str = "", index: int = 0) -> bytes | Path:
        kind = source.get("kind")
        if kind == "usb":
            self._require_cap("storage.usb.read.v1")
            return self._resolve_usb_file(source)
        if kind == "app":
            path = self._resolve_app_path(source.get("path", ""))
            if not path.is_file():
                raise _SimError("SOURCE_GONE", f"source file not found: {source.get('path')}")
            return path
        if kind == "bytes" and allow_bytes:
            raw = self._staged_images.pop((content_id, index), None)
            if raw is None:
                raise _SimError("IMAGE_NOT_STAGED", "staged image bytes not found")
            if hashlib.sha256(raw).hexdigest() != source.get("sha256"):
                raise _SimError("SOURCE_CHANGED", "staged image sha256 mismatch")
            return raw
        raise _SimError("BAD_REQUEST", f"unsupported media source kind: {kind}")

    async def start(self) -> "MockVppHost":
        self._stopping = False
        repo_sdk = str(Path(__file__).resolve().parents[2] / "sdk" / "python")
        if repo_sdk not in sys.path:
            sys.path.insert(0, repo_sdk)

        from vbot_app_sdk.broker import Robot
        from vbot_app_sdk.runtime import HttpService
        from vbot_app_sdk._transport import SimRuntime

        self._tmp = tempfile.TemporaryDirectory(prefix="vpp-sim-")
        self.work_dir = Path(self._tmp.name)
        sock_dir = self.work_dir / "run"
        sock_dir.mkdir()
        self.data_dir = self.work_dir / "data"
        self.data_dir.mkdir()
        self.temp_dir = self.work_dir / "tmp"
        self.temp_dir.mkdir()
        self.resources_dir = (self.app_dir / "resources") if (self.app_dir and (self.app_dir / "resources").is_dir()) else (self.work_dir / "resources")
        self.resources_dir.mkdir(exist_ok=True)

        broker_sock = sock_dir / "broker.sock"
        broker_urgent_sock = sock_dir / "broker-urgent.sock"
        pcm_sock = sock_dir / "pcm.sock"
        teleop_sock = sock_dir / "teleop.sock"
        image_sock = sock_dir / "image-input.sock"
        data_sock = sock_dir / "data.sock"
        data_ctrl_sock = sock_dir / "data-control.sock"
        data_urgent_sock = sock_dir / "data-urgent.sock"

        # macOS and Linux limit Unix socket names in bytes, including the temp directory.
        if not self._requested_transport and len(os.fsencode(broker_urgent_sock)) >= 104:
            self.transport = "tcp"

        # Build Runtime services matching manifest
        self.http_routes.clear()
        services_cfg: dict[str, HttpService] = {}
        mcp_host, mcp_port, mcp_path = "", 0, ""
        manifest_services = self.manifest.get("services", {})
        for name, svc in manifest_services.items():
            if svc.get("protocol") == "http":
                services_cfg[name] = HttpService(
                    protocol="http",
                    exposure="lan",
                    listen_host="127.0.0.1",
                    listen_port=_find_free_port(),
                    base_path=f"/apps/{self.app_id}/{name}/",
                    instance_id=self.run_id,
                    generation=1,
                )
            elif svc.get("protocol") == "streamable-http":
                mcp_host, mcp_port, mcp_path = "127.0.0.1", _find_free_port(), "/mcp"

        net_declared = "network.internet.v1" in self.declared_capabilities
        caps_meta = {
            "runtime_api": "vpp-2",
            "broker_api": "vpp-2",
            "runtime_profile": "python310-s100-v1",
            "network": {
                "declared": net_declared,
                "effective": bool(net_declared and self.network_effective),
                **({} if (net_declared and self.network_effective) else {"reason": "NETWORK_DISABLED" if net_declared else "NOT_DECLARED"}),
            },
        }

        self.runtime = SimRuntime(
            ipc_token=secrets.token_hex(32) if self.transport == "tcp" else "",
            app_id=self.app_id,
            app_version=self.app_version,
            installation_id=self.installation_id,
            run_id=self.run_id,
            generation=1,
            resources=self.resources_dir,
            data=self.data_dir,
            temp=self.temp_dir,
            broker_socket=broker_sock,
            mcp_host=mcp_host,
            mcp_port=mcp_port,
            mcp_path=mcp_path,
            credential=self.credential if mcp_port else "",
            data_socket=data_sock,
            capabilities=caps_meta,
            data_control_socket=data_ctrl_sock,
            services=services_cfg,
        )
        self.robot = Robot(self.runtime)

        channels = {
            broker_sock: self._handle_rpc_client,
            broker_urgent_sock: self._handle_rpc_client,
            data_ctrl_sock: self._handle_rpc_client,
            data_urgent_sock: self._handle_rpc_client,
            pcm_sock: self._handle_pcm_client,
            teleop_sock: self._handle_teleop_client,
            data_sock: self._handle_data_client,
        }
        try:
            if self.transport == "tcp":
                channels[image_sock] = self._receive_image
            else:
                self._image_server_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self._image_server_sock.bind(str(image_sock))
                self._image_server_sock.listen(16)
                self._image_server_sock.setblocking(False)
                self._spawn(self._accept_image_uploads())

            for path, handler in channels.items():
                def accept(reader, writer, callback=handler):
                    if self._stopping:
                        writer.close()
                        return
                    task = self._spawn(self._serve_client(callback, reader, writer))
                    # Cancellation before the first coroutine step skips its finally block.
                    task.add_done_callback(lambda _: writer.close())

                if self.transport == "tcp":
                    server = await asyncio.start_server(accept, "127.0.0.1", 0)
                    self.runtime.ports[path.name] = server.sockets[0].getsockname()[1]
                else:
                    server = await asyncio.start_unix_server(accept, path=str(path))
                self._servers.append(server)
        except BaseException:
            await self.stop()
            raise
        return self

    async def _serve_client(self, handler, reader, writer):
        try:
            if self.transport == "tcp":
                token = await asyncio.wait_for(reader.readexactly(32), 5)
                if not secrets.compare_digest(token, bytes.fromhex(self.runtime.ipc_token)):
                    return
            await handler(reader, writer)
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError):
            pass
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _receive_image(self, reader, writer):
        async def receive():
            line = await reader.readline()
            if len(line) > 4096:
                raise ValueError("image header too long")
            meta = json.loads(line)
            size, index, cid = meta["size"], meta["index"], meta["content_id"]
            if (type(size) is not int or not 0 < size <= 8 * 1024**2
                    or type(index) is not int or not 0 <= index < 1000
                    or not isinstance(cid, str) or len(cid) != 32):
                raise ValueError("invalid image metadata")
            data = await reader.readexactly(size)
            if hashlib.sha256(data).hexdigest() != meta["sha256"]:
                raise ValueError("image digest mismatch")
            if sum(map(len, self._staged_images.values())) + size > 32 * 1024**2:
                raise ValueError("image staging limit exceeded")
            self._staged_images[(cid, index)] = data

        try:
            await asyncio.wait_for(receive(), 5)
            result = {"ok": True}
        except (ValueError, TypeError, KeyError, asyncio.IncompleteReadError, asyncio.TimeoutError) as exc:
            result = {"ok": False, "code": "IMAGE_UPLOAD_FAILED", "message": str(exc)}
        writer.write(json.dumps(result).encode() + b"\n")
        await writer.drain()

    async def stop(self) -> None:
        self._stopping = True
        for srv in self._servers:
            srv.close()
        for task in list(self._bg_tasks):
            task.cancel()
        if self._bg_tasks:
            await asyncio.gather(*list(self._bg_tasks), return_exceptions=True)
        for srv in self._servers:
            await srv.wait_closed()
        self._servers.clear()
        if hasattr(self, "_image_server_sock"):
            try:
                self._image_server_sock.close()
            except OSError:
                pass
        for ch in list(self._event_channels.values()):
            w = ch.get("writer")
            if w:
                w.close()
        self._event_channels.clear()
        for st in list(self._binary_streams.values()):
            w = st.get("writer")
            if w:
                w.close()
        self._binary_streams.clear()
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    async def __aenter__(self) -> "MockVppHost":
        return await self.start()

    async def __aexit__(self, *_args) -> None:
        await self.stop()

    def write_sim_config(self) -> Path:
        """Write a simulator runtime descriptor used by bootstrap/launch.py."""
        assert self.work_dir is not None and self.runtime is not None
        cfg_path = self.work_dir / "sim-runtime.json"
        cfg = {
            "app_id": self.runtime.app_id,
            "app_version": self.runtime.app_version,
            "installation_id": self.runtime.installation_id,
            "run_id": self.runtime.run_id,
            "generation": self.runtime.generation,
            "app_dir": str(self.app_dir) if self.app_dir else "",
            "resources": str(self.runtime.resources),
            "data": str(self.runtime.data),
            "temp": str(self.runtime.temp),
            "ports": self.runtime.ports,
            "ipc_token": self.runtime.ipc_token,
            "broker_socket": str(self.runtime.broker_socket),
            "data_socket": str(self.runtime.data_socket),
            "data_control_socket": str(self.runtime.data_control_socket),
            "mcp_host": self.runtime.mcp_host,
            "mcp_port": self.runtime.mcp_port,
            "mcp_path": self.runtime.mcp_path,
            "credential": self.runtime.credential,
            "capabilities": self.runtime.capabilities,
            "services": {
                name: {
                    "protocol": svc.protocol,
                    "exposure": svc.exposure,
                    "listen_host": svc.listen_host,
                    "listen_port": svc.listen_port,
                    "base_path": svc.base_path,
                    "instance_id": svc.instance_id,
                    "generation": svc.generation,
                }
                for name, svc in self.runtime.services.items()
            },
        }
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        return cfg_path

    # =========================================================================
    # 1. JSON-Line RPC Dispatcher (broker.sock & data-control.sock)
    # =========================================================================

    async def _handle_rpc_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = await reader.readline()
            if not line:
                return
            req = json.loads(line.decode("utf-8"))
            if req.get("broker_api_version") != 2 or req.get("run_id") != self.run_id:
                raise _SimError("RUN_REVOKED", "invalid run_id or broker_api_version")
            method = req.get("method", "")
            params = req.get("params", {})
            result = await self._dispatch(method, params)
            resp = {"ok": True, "result": result}
        except _SimError as err:
            resp = {"ok": False, "error": err.payload()}
        except Exception as exc:
            resp = {"ok": False, "error": {"code": "INTERNAL_ERROR", "message": str(exc), "retryable": False}}
        try:
            writer.write((json.dumps(resp, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
            await writer.drain()
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    def http_service_state(self, name: str) -> str:
        route = self.http_routes.get(name)
        if route is not None:
            return route.service_state
        # An in-process SDK test can use MockVppHost without a proxy.
        return "ready" if self.audit.ready_called else "preparing"

    async def _dispatch(self, method: str, params: dict[str, Any]) -> Any:
        # ---- Runtime ----
        if method == "runtime.ready":
            self.audit.ready_called = True
            return {"state": "ready", "run_id": self.run_id}
        if method == "system.set_power_saving":
            self._require_cap("system.power_control.v1")
            if set(params) != {"enabled"} or type(params["enabled"]) is not bool:
                raise _SimError("BAD_REQUEST", "enabled must be a boolean")
            self.device.power_saving_request = params["enabled"]
            return {}
        if method == "runtime.service_state":
            self._require_cap("services.http.v1")
            self._require_cap("services.http.state.v1")
            if set(params) != {"name"} or not isinstance(params["name"], str):
                raise _SimError("BAD_REQUEST", "expected HTTP service name")
            name = params["name"]
            svc = self.runtime.services.get(name) if self.runtime else None
            if svc is None:
                raise _SimError("SERVICE_NOT_FOUND", f"unknown HTTP service: {name}")
            return {
                "name": name,
                "instance_id": svc.instance_id,
                "generation": svc.generation,
                "state": self.http_service_state(name),
            }
        if method == "capabilities":
            return {
                "api_version": 1,
                "features": sorted(self._all_caps),
                "actions": [
                    {k: v for k, v in a.items() if k != "supports_loop"}
                    for a in self.device.actions_catalog
                ],
                "expressions": list(self.device.expressions_catalog),
                "ear_light_modes": list(self.device.ear_light_modes),
                "motion_methods": ["stand", "lie_down", "head"],
                "display_available": self.device.display_available,
                "display_transitions": list(self.device.display_transitions),
            }

        # ---- Input interrupt ----
        if method == "input.state":
            self._require_cap("input.interrupt.v1")
            return {
                "ready": self.device.input_ready,
                "epoch": self.device.input_epoch,
                "active": self.device.input_active,
                "error": None,
            }
        if method == "task.watch_input":
            self._require_cap("input.interrupt.v1")
            task_id = params.get("task_id", "")
            self._watched_tasks.add(task_id)
            return {
                "ready": self.device.input_ready,
                "epoch": self.device.input_epoch,
                "active": self.device.input_active,
                "error": None,
            }
        if method == "task.cancel":
            return self._cancel_task(params.get("task_id", ""))

        # ---- Operations (actions / expression / ear_light / motion) ----
        if method == "operation.start":
            return self._op_start(params)
        if method == "operation.status":
            return self._op_status(params)
        if method == "operation.cancel":
            return self._op_cancel(params)

        # ---- Teleop (robot.teleop.v1) ----
        if method == "teleop.acquire":
            return self._teleop_acquire(params)
        if method == "teleop.state":
            return self._teleop_state(params)
        if method == "teleop.release":
            return self._teleop_release(params)

        # ---- TTS ----
        if method == "tts.speak":
            self._require_cap("tts.speak.v1")
            task_id = params.get("task_id", "")
            text = params.get("text", "")
            if task_id in self._cancelled_tasks:
                raise _SimError("TASK_CANCELLED", "task has been cancelled")
            if not isinstance(text, str) or not text.strip() or len(text) > 80:
                raise _SimError("BAD_REQUEST", "TTS text must be 1..80 non-blank characters")
            self.audit.speeches.append({"task_id": task_id, "text": text, "ts_ns": now_ns()})
            self.audit.record_event("tts", f"TTS: {text}", task_id=task_id, text=text)
            await asyncio.sleep(0.01)
            return {"state": "played", "task_id": task_id}

        # ---- Raw PCM Audio Session ----
        if method == "audio.open":
            return self._audio_open(params)
        if method == "audio.wait_playing":
            return await self._audio_wait_playing(params)
        if method == "audio.state":
            return self._audio_state(params)
        if method == "audio.finish":
            return await self._audio_finish(params)

        # ---- USB Storage ----
        if method == "storage.usb.snapshot":
            self._require_cap("storage.usb.read.v1")
            return self._usb_snapshot()
        if method == "storage.usb.list":
            self._require_cap("storage.usb.read.v1")
            return self._usb_list(params)
        if method == "storage.usb.read":
            self._require_cap("storage.usb.read.v1")
            self._require_cap("storage.usb.file_read.v1")
            return self._usb_read(params)

        # ---- File Audio Playback ----
        if method.startswith("audio.file."):
            return self._handle_audio_file(method[len("audio.file."):], params)

        # ---- Screen (Image & Slideshow) ----
        if method.startswith("screen."):
            return self._handle_screen(method[len("screen."):], params)

        # ---- Video Playback ----
        if method.startswith("video.file."):
            return self._handle_video(method[len("video.file."):], params)

        # ---- Device Data & Streams ----
        if method.startswith("data."):
            return await self._handle_data_control(method[len("data."):], params)
        if method.startswith("streams."):
            return self._handle_streams_control(method[len("streams."):], params)

        raise _SimError("BAD_REQUEST", f"unsupported method: {method}")

    # =========================================================================
    # 2. Operations & Task Cancellation
    # =========================================================================

    def _op_start(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("robot.operations.v1")
        task_id = params.get("task_id", "")
        op_id = params.get("operation_id", "")
        op_method = params.get("method", "")
        args = params.get("arguments", {})
        if task_id in self._cancelled_tasks:
            raise _SimError("TASK_CANCELLED", "cannot start operation on a cancelled task")

        existing = self._operations.get(op_id)
        if existing is not None:
            if existing["task_id"] != task_id or existing["method"] != op_method or existing["arguments"] != args:
                raise _SimError("REQUEST_CONFLICT", "operation_id reused with different arguments")
            return {"task_id": task_id, "operation_id": op_id, "state": existing["state"]}

        if op_method == "action.play":
            name = args.get("name", "")
            preset = next((a for a in self.device.actions_catalog if a["name"] == name), None)
            if preset is None:
                raise _SimError("CAPABILITY_UNAVAILABLE", f"unknown action preset: {name}")
            if "repeat_for_ms" in args:
                self._require_cap("robot.operations.loop.v1")
                dur = args["repeat_for_ms"]
                if type(dur) is not int or not 1 <= dur <= 600000:
                    raise _SimError("BAD_REQUEST", "invalid repeat_for_ms")
                if args.get("components") == "visual" or not preset.get("supports_loop", False):
                    raise _SimError("CAPABILITY_UNAVAILABLE", "preset does not support loop")
        elif op_method == "expression.show":
            expr = args.get("expression")
            if not isinstance(expr, str) or not expr.strip():
                raise _SimError("BAD_REQUEST", "expression must be a preset name string")
            if not any(e["name"] == expr for e in self.device.expressions_catalog):
                raise _SimError("CAPABILITY_UNAVAILABLE", f"unknown expression: {expr}")
        elif op_method == "ear_light.set":
            for c in ("red", "green", "blue", "brightness"):
                v = args.get(c, 255 if c == "brightness" else None)
                if type(v) is not int or not 0 <= v <= 255:
                    raise _SimError("BAD_REQUEST", f"invalid {c}")
            mode = args.get("mode", "FIXEDCOLOR")
            if mode not in self.device.ear_light_modes:
                raise _SimError("BAD_REQUEST", f"unsupported ear light mode: {mode}")
            spd = args.get("speed", 1)
            if type(spd) not in (int, float) or not (0 < spd <= 10):
                raise _SimError("BAD_REQUEST", "invalid ear light speed")
        elif op_method == "motion.head":
            for axis in ("pitch", "yaw"):
                v = args.get(axis)
                if type(v) not in (int, float) or not math.isfinite(v) or abs(v) > 1.57:
                    raise _SimError("BAD_REQUEST", f"invalid head {axis}")
        elif op_method in ("motion.stand", "motion.lie_down"):
            pass
        else:
            raise _SimError("BAD_REQUEST", f"unsupported operation method: {op_method}")

        if op_method in ("motion.stand", "motion.lie_down") or (
            op_method == "action.play" and args.get("components") != "visual"
        ):
            if any(h["phase"] != "ENDED" for h in self._teleop_sessions.values()):
                raise _SimError("TELEOP_BUSY", "body operation conflicts with active teleop session")

        record = {
            "task_id": task_id,
            "operation_id": op_id,
            "method": op_method,
            "arguments": args,
            "state": "running",
            "error_category": 0,
            "started_ns": now_ns(),
        }
        self._operations[op_id] = record
        self.audit.operations.append(record)
        self.audit.record_event("operation", f"{op_method} {args}", method=op_method, arguments=args, task_id=task_id)
        if op_method == "ear_light.set":
            self.device.active_ear_light = {
                "mode": args.get("mode", "FIXEDCOLOR"),
                "red": args.get("red", 0),
                "green": args.get("green", 0),
                "blue": args.get("blue", 0),
                "brightness": args.get("brightness", 255),
                "speed": args.get("speed", 1),
                "duration_ms": args.get("duration_ms", 10000),
            }
        elif op_method == "action.play":
            self.device.active_action = {
                "name": args.get("name"),
                "components": args.get("components", "all"),
                "repeat_for_ms": args.get("repeat_for_ms"),
            }
        elif op_method == "expression.show":
            self.device.active_expression = {
                "name": args.get("expression"),
                "duration_ms": args.get("duration_ms", 10000),
            }
        elif op_method == "motion.head":
            self.device.active_head = {
                "pitch": float(args.get("pitch", 0.0)),
                "yaw": float(args.get("yaw", 0.0)),
            }

        # Auto-complete short operations quickly in simulator so op.wait() settles smoothly
        delay_ms = min(args.get("duration_ms", args.get("repeat_for_ms", 50)), 80)

        async def finish_later():
            await asyncio.sleep(delay_ms / 1000.0)
            if record["state"] == "running":
                record["state"] = "completed"
                if op_method == "motion.stand":
                    self.device.set_motion(posture="STANDING", body_mode="FIXED_STAND")
                elif op_method == "motion.lie_down":
                    self.device.set_motion(posture="LYING", body_mode="LAYDOWN")

        self._spawn(finish_later())
        return {"task_id": task_id, "operation_id": op_id, "state": "running"}

    def _op_status(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("robot.operations.v1")
        op = self._operations.get(params.get("operation_id", ""))
        if op is None or op["task_id"] != params.get("task_id"):
            raise _SimError("FOREIGN_OPERATION", "operation not found")
        return {
            "task_id": op["task_id"],
            "operation_id": op["operation_id"],
            "state": op["state"],
            "error_category": op["error_category"],
        }

    def _op_cancel(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("robot.operations.v1")
        op = self._operations.get(params.get("operation_id", ""))
        if op is None or op["task_id"] != params.get("task_id"):
            raise _SimError("FOREIGN_OPERATION", "operation not found")
        if op["state"] == "running":
            op["state"] = "cancelled"
        return {
            "task_id": op["task_id"],
            "operation_id": op["operation_id"],
            "state": op["state"],
            "error_category": op["error_category"],
        }

    def _cancel_task(self, task_id: str) -> dict[str, Any]:
        self._cancelled_tasks.add(task_id)
        self.audit.cancelled_tasks.append(task_id)
        found = False
        for op in self._operations.values():
            if op["task_id"] == task_id:
                found = True
                if op["state"] == "running":
                    op["state"] = "cancelled"
        for sess in self._pcm_sessions.values():
            if sess["task_id"] == task_id:
                found = True
                if sess["state"] not in ("played", "stopped"):
                    sess["state"] = "stopped"
                    sess["focus"]["state"] = "released"
                    sess["focus"]["reason"] = "cancelled"
                    sess["buffered_frames"] = 0
        for h in self._teleop_sessions.values():
            if h["task_id"] == task_id and h["phase"] != "ENDED":
                found = True
                self._end_teleop(h, "task_cancelled")
        return {"state": "stopped" if found else "absent", "task_id": task_id, "unreconciled": False}

    # =========================================================================
    # 3. Raw PCM Audio Session & pcm.sock Binary Protocol
    # =========================================================================

    def _audio_open(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("audio.session.v1")
        task_id = params.get("task_id", "")
        samples = params.get("samples", 0)
        if task_id in self._cancelled_tasks:
            raise _SimError("TASK_CANCELLED", "task has been cancelled")
        if type(samples) is not int or not 1 <= samples <= 9_600_000:
            raise _SimError("BAD_REQUEST", "samples must be in 1..9600000")
        for s in self._pcm_sessions.values():
            if s["state"] in ("prepared", "playing", "draining"):
                raise _SimError("BUSY", "another audio session is active in this run")

        self._media_focus_generation += 1
        self._preempt_active_media("focus_lost")
        session_id = uuid.uuid4().hex
        sess = {
            "session_id": session_id,
            "task_id": task_id,
            "samples": samples,
            "state": "prepared",
            "last_received_sequence": 0,
            "has_last_played": False,
            "last_played_sequence": 0,
            "buffered_frames": 0,
            "pcm_bytes": bytearray(),
            "playing_event": asyncio.Event(),
            "focus": {
                "run_id": self.run_id,
                "session_id": session_id,
                "generation": self._media_focus_generation,
                "state": "active",
                "reason": "granted",
                "error": None,
            },
        }
        self._pcm_sessions[session_id] = sess
        self.audit.pcm_sessions[session_id] = sess
        return {"state": "prepared", "session_id": session_id}

    async def _handle_pcm_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = await reader.readline()
            if not line:
                return
            req = json.loads(line.decode("utf-8"))
            session_id = req.get("params", {}).get("session_id", "")
            sess = self._pcm_sessions.get(session_id)
            if req.get("method") != "audio.attach" or sess is None:
                resp = {"ok": False, "error": {"code": "FOREIGN_SESSION", "message": "unknown session"}}
                writer.write((json.dumps(resp) + "\n").encode("utf-8"))
                await writer.drain()
                return
            resp = {"ok": True, "result": {"state": "attached", "frame_bytes": 640, "protocol": "vpp-pcm-1"}}
            writer.write((json.dumps(resp) + "\n").encode("utf-8"))
            await writer.drain()

            while True:
                try:
                    header = await reader.readexactly(_VPCM_HEADER.size)
                except asyncio.IncompleteReadError:
                    break
                magic, seq, length = _VPCM_HEADER.unpack(header)
                if magic != b"VPCM" or length != 640 or seq != sess["last_received_sequence"] + 1:
                    writer.write(_VPCM_HEADER.pack(b"VPAK", seq, 1))
                    await writer.drain()
                    break
                payload = await reader.readexactly(length)
                sess["last_received_sequence"] = seq
                sess["pcm_bytes"].extend(payload)
                sess["has_last_played"] = True
                sess["last_played_sequence"] = seq
                sess["buffered_frames"] = 0
                if sess["state"] == "prepared":
                    sess["state"] = "playing"
                    sess["playing_event"].set()
                writer.write(_VPCM_HEADER.pack(b"VPAK", seq, 0))
                await writer.drain()
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _audio_wait_playing(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("audio.session.v1")
        sess = self._pcm_sessions.get(params.get("session_id", ""))
        if sess is None:
            raise _SimError("FOREIGN_SESSION", "unknown audio session")
        try:
            await asyncio.wait_for(sess["playing_event"].wait(), timeout=5.0)
        except asyncio.TimeoutError:
            raise _SimError("AUDIO_NOT_PLAYING", "no PCM frames received before timeout")
        return {"state": sess["state"]}

    def _audio_state(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("audio.session.v1")
        sess = self._pcm_sessions.get(params.get("session_id", ""))
        if sess is None:
            raise _SimError("FOREIGN_SESSION", "unknown audio session")
        result: dict[str, Any] = {
            "state": sess["state"],
            "last_received_sequence": sess["last_received_sequence"],
            "buffered_frames": sess["buffered_frames"],
        }
        if not self.enforce_capabilities or "audio.position.v1" in self.declared_capabilities:
            result["has_last_played"] = sess["has_last_played"]
            result["last_played_sequence"] = sess["last_played_sequence"]
        if not self.enforce_capabilities or "audio.focus.v1" in self.declared_capabilities:
            result["focus"] = dict(sess["focus"])
        return result

    async def _audio_finish(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("audio.session.v1")
        sess = self._pcm_sessions.get(params.get("session_id", ""))
        if sess is None:
            raise _SimError("FOREIGN_SESSION", "unknown audio session")
        expected = math.ceil(sess["samples"] / 320)
        last_seq = params.get("last_sequence")
        if last_seq != expected or sess["last_received_sequence"] != last_seq:
            raise _SimError("AUDIO_SEQUENCE", f"expected last_sequence={expected}, got {last_seq}")
        sess["state"] = "played"
        sess["focus"]["state"] = "released"
        sess["focus"]["reason"] = "completed"
        return {"state": "played"}

    def _on_audio_focus_preempted(self, reason: str) -> None:
        self._preempt_active_media(reason)

    def _preempt_active_media(self, reason: str) -> None:
        for sess in self._pcm_sessions.values():
            if sess["state"] in ("prepared", "playing"):
                sess["state"] = "stopped"
                sess["buffered_frames"] = 0
                sess["focus"]["state"] = "released"
                sess["focus"]["reason"] = reason
        if self._active_file_playback_id:
            pb = self._file_playbacks.get(self._active_file_playback_id)
            if pb and pb["state"] in ("preparing", "playing"):
                pb["state"] = "paused"
                pb["pause_reason"] = reason
                pb["pending"] = ""
        if self._active_video_id:
            vp = self._video_playbacks.get(self._active_video_id)
            if vp and vp["state"] == "playing" and vp["has_audio"]:
                vp["state"] = "paused"
                vp["audio_state"] = "paused"
                vp["pause_reason"] = reason

    # =========================================================================
    # 4. USB Read-only Storage
    # =========================================================================

    def _usb_snapshot(self) -> dict[str, Any]:
        if self.device.usb_root is None or not self.device.usb_root.is_dir():
            return {
                "state": "absent",
                "generation": "",
                "revision": self.device.usb_revision,
                "volume_id": "",
                "readonly": True,
            }
        return {
            "state": "ready",
            "generation": self.device.usb_generation,
            "revision": self.device.usb_revision,
            "volume_id": self.device.usb_volume_id,
            "readonly": True,
        }

    def _usb_list(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.device.usb_root is None or params.get("generation") != self.device.usb_generation:
            raise _SimError("STALE_CURSOR", "USB generation mismatch or unmounted")
        directory = str(params.get("directory", "")).lstrip("/")
        cursor = int(params.get("cursor") or 0)
        base = (self.device.usb_root / directory).resolve()
        if not base.is_relative_to(self.device.usb_root) or not base.is_dir():
            raise _SimError("SOURCE_GONE", f"directory not found: {directory}")

        items = []
        for entry in sorted(base.iterdir(), key=lambda p: p.name):
            if entry.is_symlink():
                continue
            if not (entry.is_dir() or entry.is_file()):
                continue
            st = entry.stat()
            rel = entry.relative_to(self.device.usb_root).as_posix()
            ver = f"{st.st_size}:{st.st_mtime_ns}"
            items.append({
                "name": entry.name,
                "path": rel,
                "is_directory": entry.is_dir(),
                "size_bytes": 0 if entry.is_dir() else st.st_size,
                "file": {
                    "generation": self.device.usb_generation,
                    "path": rel,
                    "version": ver,
                    "kind": "usb",
                },
            })
        page_size = 50
        page = items[cursor:cursor + page_size]
        next_cursor = str(cursor + page_size) if cursor + page_size < len(items) else ""
        return {"entries": page, "cursor": next_cursor}

    def _usb_read(self, params: dict[str, Any]) -> dict[str, Any]:
        target = self._resolve_usb_file(params.get("file", {}))
        offset = params.get("offset", 0)
        size = params.get("size", 32768)
        with target.open("rb") as fp:
            fp.seek(offset)
            chunk = fp.read(size)
        return {"data": base64.b64encode(chunk).decode("ascii")}

    # =========================================================================
    # 5. File Audio Playback
    # =========================================================================

    def _probe_audio_duration_ms(self, path: Path) -> tuple[str, int]:
        ext = path.suffix.lower()
        if ext == ".wav":
            try:
                with wave.open(str(path), "rb") as wf:
                    ms = int(wf.getnframes() * 1000 / max(1, wf.getframerate()))
                    return "wav", max(100, ms)
            except wave.Error:
                pass
        if ext == ".mp3":
            return "mp3", 30_000
        if ext == ".flac":
            return "flac", 30_000
        return ext.lstrip(".") or "audio", 30_000

    def _handle_audio_file(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("audio.file.v1")
        if action == "set_volume":
            self._require_cap("audio.file.volume.v1")
            pct = params.get("percent")
            if type(pct) is not int or not 0 <= pct <= 100:
                raise _SimError("INVALID_VOLUME", "percent must be 0..100")
            self.audit.file_volume_percent = pct
            return {"percent": pct}

        if action in ("play", "continue"):
            if action == "continue":
                self._require_cap("audio.file.continue.v1")
                after = params.get("after", "")
                prev = self._file_playbacks.get(after)
                if prev is None:
                    raise _SimError("NOT_NATURAL_END", "previous playback not found")
                if prev["state"] != "completed":
                    raise _SimError("NOT_NATURAL_END", "previous playback did not complete naturally")
                if prev["focus_generation"] != self._media_focus_generation:
                    raise _SimError("AUDIO_FOCUS_LOST", "a newer media request took focus")

            pb_id = params.get("playback_id", "")
            source = params.get("source", {})
            existing = self._file_playbacks.get(pb_id)
            if existing is not None:
                if existing["source"] != source:
                    raise _SimError("REQUEST_CONFLICT", "playback_id reused with different source")
                return self._file_playback_snapshot(existing)

            path = self._resolve_media_source(source)
            assert isinstance(path, Path)
            fmt, duration_ms = self._probe_audio_duration_ms(path)
            if duration_ms > 600_000:
                raise _SimError("AUDIO_DURATION_EXCEEDED", "audio exceeds 600 seconds")

            self._media_focus_generation += 1
            self._preempt_active_media("focus_lost")
            pb = {
                "playback_id": pb_id,
                "source": source,
                "state": "preparing",
                "version": 1,
                "position_ms": 0,
                "duration_ms": duration_ms,
                "pending": "",
                "error": None,
                "pause_reason": "",
                "focus_generation": self._media_focus_generation,
                "source_format": fmt,
                "output_started": False,
                "started_at": time.monotonic(),
            }
            self._file_playbacks[pb_id] = pb
            self._active_file_playback_id = pb_id
            self.audit.file_playbacks[pb_id] = pb

            async def start_playing():
                await asyncio.sleep(0.02)
                if pb["state"] == "preparing":
                    pb["state"] = "playing"
                    pb["output_started"] = True
                    pb["version"] += 1
                    pb["started_at"] = time.monotonic()

            self._spawn(start_playing())
            return self._file_playback_snapshot(pb)

        pb_id = params.get("playback_id", "")
        pb = self._file_playbacks.get(pb_id)
        if pb is None:
            raise _SimError("FOREIGN_SESSION", f"unknown playback_id: {pb_id}")
        self._advance_file_playback(pb)

        if action == "state":
            return self._file_playback_snapshot(pb)
        if action == "pause":
            if pb["state"] in ("preparing", "playing"):
                pb["state"] = "paused"
                pb["pause_reason"] = "user"
                pb["version"] += 1
            return self._file_playback_snapshot(pb)
        if action == "resume":
            if pb["state"] == "paused":
                self._media_focus_generation += 1
                pb["focus_generation"] = self._media_focus_generation
                pb["state"] = "playing"
                pb["pause_reason"] = ""
                pb["output_started"] = True
                pb["started_at"] = time.monotonic()
                pb["version"] += 1
            return self._file_playback_snapshot(pb)
        if action == "seek":
            pos = params.get("position_ms")
            if type(pos) is not int or pos < 0 or pos > pb["duration_ms"]:
                raise _SimError("INVALID_POSITION", "position_ms out of range")
            pb["position_ms"] = pos
            pb["started_at"] = time.monotonic()
            pb["version"] += 1
            if pos >= pb["duration_ms"]:
                pb["state"] = "completed"
            return self._file_playback_snapshot(pb)
        if action == "stop":
            if pb["state"] not in ("completed", "stopped", "failed"):
                pb["state"] = "stopped"
                pb["version"] += 1
            return self._file_playback_snapshot(pb)
        raise _SimError("BAD_REQUEST", f"unsupported audio.file action: {action}")

    def _advance_file_playback(self, pb: dict[str, Any]) -> None:
        if pb["state"] == "playing":
            elapsed = int((time.monotonic() - pb["started_at"]) * 1000 * self.file_playback_speed)
            if elapsed > 0:
                pb["position_ms"] = min(pb["duration_ms"], pb["position_ms"] + elapsed)
                pb["started_at"] = time.monotonic()
                if pb["position_ms"] >= pb["duration_ms"]:
                    pb["state"] = "completed"
                    pb["version"] += 1

    def _file_playback_snapshot(self, pb: dict[str, Any]) -> dict[str, Any]:
        return {
            "playback_id": pb["playback_id"],
            "state": pb["state"],
            "version": pb["version"],
            "position_ms": pb["position_ms"],
            "duration_ms": pb["duration_ms"],
            "pending": pb["pending"],
            "error": pb["error"],
            "pause_reason": pb["pause_reason"],
            "focus_generation": pb["focus_generation"],
            "source_format": pb["source_format"],
            "output_started": pb["output_started"],
        }

    # =========================================================================
    # 6. Screen (Static Image, GIF, Slideshow, Transition) & image-input.sock
    # =========================================================================

    async def _accept_image_uploads(self) -> None:
        loop = asyncio.get_running_loop()
        while True:
            try:
                conn, _ = await loop.sock_accept(self._image_server_sock)
            except (asyncio.CancelledError, OSError):
                return
            self._spawn(self._handle_image_upload_conn(conn))

    async def _handle_image_upload_conn(self, conn: socket.socket) -> None:
        loop = asyncio.get_running_loop()
        conn.setblocking(False)
        try:
            header = bytearray()
            fds = array.array("i")
            cmsg_space = socket.CMSG_SPACE(fds.itemsize * 4)
            # Read with recvmsg so SCM_RIGHTS is never dropped if coalesced with the header line
            while not (b"\n" in header and len(fds) > 0) and len(header) <= 4096:
                try:
                    msg, ancdata, _flags, _addr = conn.recvmsg(4096, cmsg_space)
                except BlockingIOError:
                    await asyncio.sleep(0.005)
                    continue
                if not msg and not ancdata:
                    break
                header.extend(msg)
                for cmsg_level, cmsg_type, cmsg_data in ancdata:
                    if cmsg_level == socket.SOL_SOCKET and cmsg_type == socket.SCM_RIGHTS:
                        fds.frombytes(cmsg_data[:len(cmsg_data) - (len(cmsg_data) % fds.itemsize)])
            nl = header.find(b"\n")
            if nl < 0 or not fds:
                await loop.sock_sendall(conn, b'{"ok":false,"code":"IMAGE_UPLOAD_FAILED","message":"missing header or fd"}\n')
                return
            meta = json.loads(header[:nl].decode("utf-8"))
            fd = fds[0]
            for extra_fd in fds[1:]:
                os.close(extra_fd)
            try:
                with os.fdopen(fd, "rb") as fp:
                    data = fp.read()
            except Exception:
                os.close(fd)
                raise
            self._staged_images[(meta["content_id"], int(meta["index"]))] = data
            await loop.sock_sendall(conn, b'{"ok":true}\n')
        except Exception as exc:
            try:
                await loop.sock_sendall(
                    conn,
                    (json.dumps({"ok": False, "code": "IMAGE_UPLOAD_FAILED", "message": str(exc)}) + "\n").encode(),
                )
            except OSError:
                pass
        finally:
            conn.close()

    def _on_screen_cover_changed(self, covered: bool) -> None:
        if self._active_screen_id:
            sc = self._screen_contents.get(self._active_screen_id)
            if sc and sc["state"] in ("showing", "paused"):
                if covered:
                    sc["display_state"] = "covered"
                    if sc["on_covered"] == "pause":
                        sc["state"] = "paused"
                        sc["pause_reason"] = "covered"
                else:
                    sc["display_state"] = "visible"
                    if sc["pause_reason"] == "covered":
                        sc["state"] = "showing"
                        sc["pause_reason"] = None
        if self._active_video_id:
            vp = self._video_playbacks.get(self._active_video_id)
            if vp and vp["state"] in ("playing", "paused"):
                if covered:
                    vp["display_state"] = "covered"
                    if vp["on_covered"] == "pause":
                        vp["state"] = "paused"
                        vp["pause_reason"] = "covered"
                        if vp["has_audio"]:
                            vp["audio_state"] = "paused"
                else:
                    vp["display_state"] = "visible"
                    if vp["pause_reason"] == "covered":
                        vp["state"] = "playing"
                        vp["pause_reason"] = None
                        if vp["has_audio"]:
                            vp["audio_state"] = "playing"

    def _is_gif(self, resolved: bytes | Path) -> bool:
        if isinstance(resolved, bytes):
            return resolved[:6] in (b"GIF87a", b"GIF89a")
        return resolved.suffix.lower() == ".gif"

    def _preview_image(self, source: bytes | Path) -> tuple[bytes, str]:
        raw = source if isinstance(source, bytes) else source.read_bytes()
        if raw[:6] in (b"GIF87a", b"GIF89a"):
            return raw, "image/gif"
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            return raw, "image/png"
        return raw, "image/jpeg"

    def _handle_screen(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("display.image.v1")
        if action == "stage_playlist":
            self._require_cap("display.slideshow.v1")
            cid = params["content_id"]
            self._staged_playlists.setdefault(cid, []).extend(params["slides"])
            return {"ok": True}

        if action in ("show_image", "show_slideshow"):
            if action == "show_slideshow":
                self._require_cap("display.slideshow.v1")
            if params.get("transition") and params["transition"].get("type", "none") != "none":
                self._require_cap("display.transition.v1")
            if self._active_video_id:
                vp = self._video_playbacks.get(self._active_video_id)
                if vp and vp["state"] in ("preparing", "playing", "paused"):
                    raise _SimError("BUSY", "stop active video before showing screen images")

            cid = params["content_id"]
            first_resolved: bytes | Path | None = None
            preview_slides = []
            if action == "show_image":
                resolved = self._resolve_media_source(params["source"], allow_bytes=True, content_id=cid, index=0)
                first_resolved = resolved
                animated = self._is_gif(resolved)
                if animated:
                    self._require_cap("display.image.animated.v1")
                slide_count = 1
                interval_ms = params.get("duration_ms") or None
            else:
                slides = params["slides"]
                if isinstance(slides, dict):
                    slides = self._staged_playlists.get(cid, [])
                animated = False
                for idx, slide in enumerate(slides):
                    resolved = self._resolve_media_source(slide["source"], allow_bytes=True, content_id=cid, index=idx)
                    # Bytes are consumed during staging. Revalidate file references on selection.
                    preview_slides.append(resolved if isinstance(resolved, bytes) else slide["source"])
                    if first_resolved is None:
                        first_resolved = resolved
                    if self._is_gif(resolved):
                        self._require_cap("display.image.animated.v1")
                        animated = True
                slide_count = len(slides)
                interval_ms = params["interval_ms"]

            if first_resolved is None:
                raise _SimError("SLIDESHOW_EMPTY", "no slides to display")
            self.device.current_screen_image = self._preview_image(first_resolved)
            self._preview_slides = preview_slides
            self.audit.record_event("screen", f"{action} slides={slide_count}", content_id=cid, action=action, slides=slide_count)

            if self._active_screen_id and self._active_screen_id in self._screen_contents:
                old = self._screen_contents[self._active_screen_id]
                if old["state"] not in ("ended", "failed"):
                    old["state"] = "ended"
                    old["display_state"] = "ended"
                    old["end_reason"] = "replaced"

            self._screen_generation += 1
            covered = self.device.screen_covered
            on_covered = params.get("on_covered", "continue")
            sc = {
                "content_id": cid,
                "kind": action,
                "slide_count": slide_count,
                "fit": params.get("fit", "contain"),
                "background": params.get("background", "000000"),
                "interval_ms": interval_ms,
                "on_covered": on_covered,
                "state": "paused" if (covered and on_covered == "pause") else "showing",
                "shown": not covered,
                "end_reason": None,
                "media_time_ms": 0,
                "index": 0 if action == "show_slideshow" else None,
                "remaining_ms": interval_ms,
                "late_switch": 0,
                "skipped": 0,
                "display_state": "covered" if covered else "visible",
                "pause_reason": "covered" if (covered and on_covered == "pause") else None,
                "generation": self._screen_generation,
                "animated": animated,
                "frame_index": 0 if animated else None,
                "loop_index": 0 if animated else None,
                "error": None,
            }
            self._screen_contents[cid] = sc
            self._active_screen_id = cid
            self.audit.screen_contents[cid] = sc
            return self._screen_snapshot(sc)

        cid = params.get("content_id", "")
        sc = self._screen_contents.get(cid)
        if sc is None:
            raise _SimError("FOREIGN_SESSION", f"unknown content_id: {cid}")

        if action == "state":
            return self._screen_snapshot(sc)
        if action == "stop":
            sc["state"] = "ended"
            sc["display_state"] = "ended"
            sc["end_reason"] = "stopped"
            if cid == self._active_screen_id:
                self.device.current_screen_image = None
                self._preview_slides.clear()
            return self._screen_snapshot(sc)
        if action == "pause":
            sc["state"] = "paused"
            sc["pause_reason"] = "user"
            return self._screen_snapshot(sc)
        if action == "resume":
            sc["state"] = "showing"
            sc["pause_reason"] = None
            sc["display_state"] = "covered" if self.device.screen_covered else "visible"
            return self._screen_snapshot(sc)
        if action in ("next", "previous", "go_to"):
            if cid != self._active_screen_id or not self._preview_slides:
                raise _SimError("FOREIGN_SESSION", "no active slideshow for this content")
            if action == "go_to":
                idx = params["index"]
                if not 0 <= idx < sc["slide_count"]:
                    raise _SimError("BAD_REQUEST", "index out of range")
            else:
                idx = (sc["index"] + (1 if action == "next" else -1)) % sc["slide_count"]
            source = self._preview_slides[idx]
            resolved = self._resolve_media_source(source) if isinstance(source, dict) else source
            self.device.current_screen_image = self._preview_image(resolved)
            sc["index"] = idx
            return self._screen_snapshot(sc)
        if action == "set_interval":
            sc["interval_ms"] = params["interval_ms"]
            sc["remaining_ms"] = params["interval_ms"]
            return self._screen_snapshot(sc)
        raise _SimError("BAD_REQUEST", f"unsupported screen action: {action}")

    def _screen_snapshot(self, sc: dict[str, Any]) -> dict[str, Any]:
        return {
            k: sc[k]
            for k in (
                "content_id", "state", "shown", "end_reason", "media_time_ms",
                "index", "remaining_ms", "late_switch", "skipped",
                "display_state", "pause_reason", "generation",
                "animated", "frame_index", "loop_index", "error",
            )
        }

    # =========================================================================
    # 7. Video File Playback
    # =========================================================================

    def _handle_video(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("video.file.v1")
        if action == "play":
            pb_id = params["playback_id"]
            source = params["source"]
            self._resolve_media_source(source)
            audio_policy = params.get("audio", "auto")
            has_audio = audio_policy != "off"
            self._media_focus_generation += 1
            if has_audio:
                self._preempt_active_media("focus_lost")
            covered = self.device.screen_covered
            on_covered = params.get("on_covered", "continue")
            vp = {
                "playback_id": pb_id,
                "source": source,
                "on_covered": on_covered,
                "state": "paused" if (covered and on_covered == "pause") else "playing",
                "position_ms": 0,
                "duration_ms": 60_000,
                "generation": 1,
                "output_started": True,
                "shown": not covered,
                "has_audio": has_audio,
                "audio_state": ("paused" if (covered and on_covered == "pause") else "playing") if has_audio else "off",
                "sync": "audio" if has_audio else "local",
                "pause_reason": "covered" if (covered and on_covered == "pause") else None,
                "pending": None,
                "display_state": "covered" if covered else "visible",
                "error": None,
                "audio_codec": "aac" if has_audio else None,
                "dropped_frames": {},
                "queue_free_frames": 8,
                "buffered_until_pts_ms": 1000,
                "last_presented_pts_ms": 0,
            }
            self._video_playbacks[pb_id] = vp
            self._active_video_id = pb_id
            self.audit.video_playbacks[pb_id] = vp
            return self._video_snapshot(vp)

        pb_id = params.get("playback_id", "")
        vp = self._video_playbacks.get(pb_id)
        if vp is None:
            raise _SimError("FOREIGN_SESSION", f"unknown video playback_id: {pb_id}")
        if action == "state":
            return self._video_snapshot(vp)
        if action == "pause":
            vp["state"] = "paused"
            vp["pause_reason"] = "user"
            if vp["has_audio"]:
                vp["audio_state"] = "paused"
            return self._video_snapshot(vp)
        if action == "resume":
            vp["state"] = "playing"
            vp["pause_reason"] = None
            if vp["has_audio"]:
                vp["audio_state"] = "playing"
            return self._video_snapshot(vp)
        if action == "seek":
            pos = params["position_ms"]
            if type(pos) is not int or pos < 0 or pos > vp["duration_ms"]:
                raise _SimError("INVALID_POSITION", "position_ms out of range")
            vp["position_ms"] = pos
            vp["last_presented_pts_ms"] = pos
            vp["generation"] += 1
            return self._video_snapshot(vp)
        if action == "stop":
            vp["state"] = "stopped"
            vp["display_state"] = "ended"
            if vp["has_audio"]:
                vp["audio_state"] = "stopped"
            if self._active_video_id == pb_id:
                self._active_video_id = None
            return self._video_snapshot(vp)
        raise _SimError("BAD_REQUEST", f"unsupported video action: {action}")

    def _video_snapshot(self, vp: dict[str, Any]) -> dict[str, Any]:
        return {
            k: vp[k]
            for k in (
                "playback_id", "state", "position_ms", "duration_ms", "generation",
                "output_started", "shown", "has_audio", "audio_state", "sync",
                "pause_reason", "pending", "display_state", "error", "audio_codec",
                "dropped_frames", "queue_free_frames", "buffered_until_pts_ms",
                "last_presented_pts_ms",
            )
        }

    # =========================================================================
    # 8. Device Data & Streams Control + VPD2 Binary Protocol (data.sock)
    # =========================================================================

    def _require_data_cap(self, capability: str, is_stream: bool = False) -> None:
        self._require_cap("device.streams.v1" if is_stream else "device.data.v1")
        self._require_cap(capability)

    def _validate_max_hz(self, capability: str, max_hz: Any) -> float | None:
        if max_hz is None:
            return None
        if type(max_hz) not in (int, float) or not math.isfinite(max_hz) or max_hz <= 0:
            raise _SimError("BAD_REQUEST", "max_hz must be a positive finite number")
        info = self._by_id.get(capability, {})
        cap_max_hz = info.get("max_hz")
        can_downsample = info.get("supports_max_hz_downsample", info.get("kind") == "state")
        if cap_max_hz is not None:
            if max_hz > cap_max_hz:
                raise _SimError(
                    "BAD_REQUEST",
                    f"max_hz={max_hz} exceeds catalog limit {cap_max_hz} Hz for {capability}",
                )
            if not can_downsample and max_hz != cap_max_hz:
                raise _SimError(
                    "BAD_REQUEST",
                    f"{capability} does not support max_hz downsampling (omit max_hz or use {cap_max_hz})",
                )
        return float(max_hz)

    def _ensure_power_heartbeat(self) -> None:
        if self._power_heartbeat is None or self._power_heartbeat.done():
            self._power_heartbeat = self._spawn(self._publish_power_heartbeats())

    async def _publish_power_heartbeats(self) -> None:
        cap = "system.power_state.v1"
        while True:
            await asyncio.sleep(1)
            if not self.device._subscribers.get(cap):
                return
            current = self.device.get_state_record(cap)
            if current is not None and cap not in self.device.unavailable_sources:
                self.device.set_power_saving(current["value"]["in_power_saving"])

    async def _handle_data_control(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "discover":
            self._require_cap("device.data.v1")
            caps = [
                self._by_id[c]
                for c in sorted(self.declared_capabilities)
                if c in self._by_id and self._by_id[c]["kind"] not in ("control", "platform")
            ]
            return {"capabilities": caps}

        if action == "describe":
            self._require_cap("device.data.v1")
            cap = params.get("capability", "")
            info = self._by_id.get(cap)
            if info is None:
                raise _SimError("CAPABILITY_UNAVAILABLE", f"unknown capability: {cap}")
            return {
                "capability": cap,
                "kind": info["kind"],
                "operations": info.get("operations", []),
                "max_hz": info.get("max_hz"),
                "limits": {
                    "rate_bytes_per_sec": info.get("rate_bytes_per_sec", 0),
                    "burst_bytes": info.get("burst_bytes", 0),
                    "max_hz": info.get("max_hz"),
                },
                "available": self.device.get_state_record(cap) is not None,
            }

        if action == "diagnostics":
            self._require_cap("device.data.v1")
            return {
                "active_subscriptions": len(self._subscriptions),
                "active_streams": len(self._binary_streams),
                "telemetry": dict(self._telemetry),
            }

        if action == "telemetry":
            sid = params.get("stream_id", "")
            self._telemetry[sid] = dict(params)
            return {"ok": True}

        if action == "get":
            cap = params.get("capability", "")
            self._require_data_cap(cap, is_stream=False)
            fault = self.device.unavailable_sources.get(cap)
            if fault:
                raise _SimError(fault, f"injected source fault ({fault}) for {cap}")
            rec = self.device.get_state_record(cap)
            if rec is None:
                raise _SimError("NO_DATA", f"no data available for {cap}")
            if cap == "system.power_state.v1" and (
                now_ns() - rec["host_received_monotonic_ns"] > params.get("max_age_ms", 2000) * 1_000_000
            ):
                # A snapshot can be the only consumer. Wait for a fresh heartbeat or transition.
                changed = asyncio.Event()
                def on_update(_record):
                    changed.set()
                self.device.register_data_listener(cap, on_update)
                self._ensure_power_heartbeat()
                try:
                    await asyncio.wait_for(changed.wait(), params.get("timeout_ms", 2000) / 1000)
                except asyncio.TimeoutError:
                    raise _SimError("STALE_DATA", f"no fresh sample for {cap}") from None
                finally:
                    self.device.unregister_data_listener(cap, on_update)
                rec = self.device.get_state_record(cap)
            meta = {k: v for k, v in rec.items() if k != "value"}
            return {"value": rec["value"], "metadata": meta}

        if action == "query":
            cap = params.get("capability", "")
            self._require_data_cap(cap, is_stream=False)
            if self._by_id.get(cap, {}).get("kind") == "state":
                raise _SimError("INVALID_OPERATION", f"{cap} is a state source, use data.get or data.subscribe")
            if cap == "system.firmware_version.motor.v1":
                ids = params.get("arguments", {}).get("ids", [])
                versions = (
                    [m for m in self.device.motor_versions if m["device_id"] in ids]
                    if ids
                    else list(self.device.motor_versions)
                )
                return {
                    "success": True,
                    "service_success": True,
                    "status": "OK",
                    "message": "ok",
                    "versions": versions,
                }
            raise _SimError("CAPABILITY_UNAVAILABLE", f"unsupported query: {cap}")

        if action == "subscribe":
            cap = params.get("capability", "")
            self._require_data_cap(cap, is_stream=False)
            max_hz = self._validate_max_hz(cap, params.get("max_hz"))
            if cap == "system.power_state.v1":
                max_hz = None  # Deliver transitions between heartbeats without pacing.
            active_subs = sum(1 for s in self._subscriptions.values() if not s["closed"])
            if active_subs >= self.max_run_subscriptions:
                raise _SimError("RESOURCE_EXHAUSTED", "run receive-session quota reached")
            stream_id = uuid.uuid4().hex
            attach_cred = uuid.uuid4().hex
            sub = {
                "stream_id": stream_id,
                "capability": cap,
                "attach_credential": attach_cred,
                "stream_epoch": 1,
                "sequence": 0,
                "event_sequence": 0,
                "max_hz": max_hz,
                "pace": DataPace(),
                "delivery": params.get("delivery"),
                "last_sent_at": 0.0,
                "channel_epoch": None,
                "closed": False,
                "events": [],
                "listener": None,
            }
            self._subscriptions[stream_id] = sub
            return {
                "stream_id": stream_id,
                "stream_epoch": 1,
                "attach_credential": attach_cred,
                "capability": {"id": cap, "max_bytes": 65536, "limits": {"source_silence_ms": 0}},
            }

        if action == "events_open":
            self._event_epoch += 1
            cred = uuid.uuid4().hex
            self._event_channels[self._event_epoch] = {
                "credential": cred,
                "writer": None,
                "lock": asyncio.Lock(),
            }
            return {"event_epoch": self._event_epoch, "credential": cred}

        if action == "events_close":
            epoch = params.get("event_epoch")
            ch = self._event_channels.pop(epoch, None)
            if ch and ch.get("writer"):
                ch["writer"].close()
            return {"closed": True}

        if action == "subscription_attach":
            sid = params.get("stream_id", "")
            epoch = params.get("event_epoch")
            sub = self._subscriptions.get(sid)
            ch = self._event_channels.get(epoch)
            if sub is None or ch is None or sub["attach_credential"] != params.get("credential"):
                raise _SimError("DATA_PROTOCOL", "invalid subscription attach credentials")
            sub["channel_epoch"] = epoch

            def on_record(record: dict[str, Any]) -> None:
                if sub["closed"]:
                    return
                if sub["max_hz"]:
                    now = time.monotonic()
                    if sub["pace"].should_skip(sub["max_hz"], now):
                        return
                    sub["pace"].record(sub["max_hz"], now)
                    sub["last_sent_at"] = now
                self._spawn(self._send_vpd2_event_sample(epoch, sub, record))

            sub["listener"] = on_record
            self.device.register_data_listener(sub["capability"], on_record)

            # For state capabilities, immediately deliver the latest cached snapshot
            info = self._by_id.get(sub["capability"], {})
            if sub["capability"] == "system.power_state.v1":
                self._ensure_power_heartbeat()
            elif info.get("kind") == "state":
                cached = self.device.get_state_record(sub["capability"])
                if cached is not None:
                    on_record(cached)

            return {"attached": True}

        raise _SimError("BAD_REQUEST", f"unsupported data method: data.{action}")

    def _handle_streams_control(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action in ("open", "capture"):
            cap = params.get("capability", "")
            self._require_data_cap(cap, is_stream=True)
            if cap == "camera.jpeg.v1":
                now = time.monotonic()
                if self._last_jpeg_at and (now - self._last_jpeg_at) < 0.95:
                    raise _SimError(
                        "RATE_LIMITED",
                        "JPEG requests require a one-second interval per run",
                        retryable=True,
                        scope="run",
                        retry_after_ms=int((1.0 - (now - self._last_jpeg_at)) * 1000) + 1,
                    )
                self._last_jpeg_at = now
            max_hz = self._validate_max_hz(cap, params.get("max_hz"))
            if action == "open":
                active_streams = sum(1 for s in self._binary_streams.values() if not s["closed"] and s["action"] == "open")
                if active_streams >= self.max_run_streams:
                    raise _SimError("RESOURCE_EXHAUSTED", "run media stream quota reached")
            stream_id = uuid.uuid4().hex
            attach_cred = uuid.uuid4().hex
            st = {
                "stream_id": stream_id,
                "capability": cap,
                "action": action,
                "arguments": params.get("arguments", {}),
                "profile": params.get("profile"),
                "max_hz": max_hz,
                "pace": DataPace(),
                "attach_credential": attach_cred,
                "stream_epoch": 1,
                "sequence": 0,
                "state": "open",
                "events": [{"sequence": 1, "event": "opened", "timestamp_ns": now_ns()}],
                "writer": None,
                "pusher": None,
                "closed": False,
            }
            self._binary_streams[stream_id] = st
            return {
                "stream_id": stream_id,
                "stream_epoch": 1,
                "attach_credential": attach_cred,
                "capability": {"id": cap, "max_bytes": 4 * 1024 * 1024, "limits": {"source_silence_ms": 0}},
            }

        sid = params.get("stream_id", "")
        st = self._binary_streams.get(sid) or self._subscriptions.get(sid)
        if action == "state":
            if st is None:
                return {"state": "closed"}
            return {"state": "closed" if st.get("closed") else st.get("state", "open"), "error": None}
        if action == "events":
            if st is None:
                return {"state": "closed", "events": []}
            after = params.get("after_sequence", 0)
            evs = [e for e in st.get("events", []) if e["sequence"] > after]
            return {"state": "closed" if st.get("closed") else st.get("state", "open"), "events": evs}
        if action == "close":
            if sid in self._subscriptions:
                sub = self._subscriptions[sid]
                sub["closed"] = True
                if sub.get("listener"):
                    self.device.unregister_data_listener(sub["capability"], sub["listener"])
            if sid in self._binary_streams:
                bst = self._binary_streams[sid]
                bst["closed"] = True
                bst["state"] = "closed"
                if bst.get("pusher"):
                    self.device.unregister_stream_pusher(bst["capability"], bst["pusher"])
                if bst.get("writer"):
                    bst["writer"].close()
            return {"state": "closed"}
        raise _SimError("BAD_REQUEST", f"unsupported streams method: streams.{action}")

    async def _handle_data_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            line = await reader.readline()
            if not line:
                return
            hello = json.loads(line.decode("utf-8"))

            # Shared event channel
            if hello.get("channel") == "events":
                epoch = hello.get("event_epoch")
                ch = self._event_channels.get(epoch)
                if ch is None or ch["credential"] != hello.get("credential"):
                    writer.write(b'{"ok":false}\n')
                    await writer.drain()
                    writer.close()
                    return
                ch["writer"] = writer
                writer.write((json.dumps({"ok": True, "event_epoch": epoch}) + "\n").encode("utf-8"))
                await writer.drain()
                # Hold connection open until client disconnects or channel closes
                while await reader.read(64):
                    pass
                return

            # Dedicated binary media stream
            sid = hello.get("stream_id", "")
            st = self._binary_streams.get(sid)
            if st is None or st["attach_credential"] != hello.get("credential"):
                writer.close()
                return
            st["writer"] = writer
            write_lock = asyncio.Lock()

            async def send_frame(payload: bytes, extra_meta: dict[str, Any]) -> None:
                if st["closed"] or writer.is_closing():
                    return
                async with write_lock:
                    st["sequence"] += 1
                    meta = {
                        "stream_id": sid,
                        "stream_epoch": st["stream_epoch"],
                        "delivery_sequence": st["sequence"],
                        "capability": st["capability"],
                        "host_received_monotonic_ns": now_ns(),
                        "validity": "ok",
                        **extra_meta,
                    }
                    meta_bytes = json.dumps(meta, separators=(",", ":")).encode("utf-8")
                    hdr = _VPD2_HEADER.pack(
                        b"VPD2", 2, _VPD2_HEADER.size, len(meta_bytes), len(payload),
                        bytes.fromhex(sid), st["stream_epoch"], st["sequence"], 0, 0,
                    )
                    try:
                        writer.write(hdr + meta_bytes + payload)
                        await writer.drain()
                    except (ConnectionError, OSError):
                        st["closed"] = True

            if st["capability"] == "camera.jpeg.v1":
                cam = st["arguments"].get("camera", "left")
                jpeg_bytes, w, h = self.device.camera_jpeg.get(cam, self.device.camera_jpeg["left"])
                await send_frame(jpeg_bytes, {
                    "camera": cam,
                    "width": w,
                    "height": h,
                    "capture_timestamp_ns": wall_ns(),
                })
                st["closed"] = True
                return

            def pusher(payload: bytes, extra_meta: dict[str, Any]) -> None:
                if st["closed"]:
                    return
                if st["max_hz"]:
                    now = time.monotonic()
                    if st["pace"].should_skip(st["max_hz"], now):
                        return
                    st["pace"].record(st["max_hz"], now)
                self._spawn(send_frame(payload, extra_meta))

            st["pusher"] = pusher
            self.device.register_stream_pusher(st["capability"], pusher)

            def push_once() -> None:
                if st["capability"].endswith(".v1") and ".video.h265" in st["capability"]:
                    cam = "left" if ".left." in st["capability"] else "right"
                    cap = st["capability"]
                    prof = "quarter" if ".quarter." in cap else ("half" if ".half." in cap else "full")
                    self.device.push_h265_frame(camera=cam, profile=st.get("profile") or prof)
                elif st["capability"] == "audio.microphone.v1":
                    self.device.push_mic_pcm()
                elif st["capability"] == "perception.bev_map.v1":
                    self.device.push_bev_map()
                elif st["capability"] == "perception.depth.v1":
                    self.device.push_depth_frame()

            # Automatically feed an initial synthetic frame for continuous streams
            push_once()

            ticker_task: asyncio.Task | None = None
            if self.stream_tick_hz > 0 and st["capability"] != "audio.remote.utterances.v1":
                tick_interval = 1.0 / self.stream_tick_hz

                async def _stream_ticker() -> None:
                    while not st["closed"]:
                        await asyncio.sleep(tick_interval)
                        if st["closed"]:
                            break
                        if st["capability"] in self.device.unavailable_sources:
                            continue
                        push_once()

                ticker_task = self._spawn(_stream_ticker())

            while not st["closed"]:
                try:
                    data = await asyncio.wait_for(reader.read(64), timeout=0.5)
                    if not data:
                        break
                except asyncio.TimeoutError:
                    continue
                except (ConnectionError, OSError):
                    break
        finally:
            if "ticker_task" in locals() and ticker_task is not None and not ticker_task.done():
                ticker_task.cancel()
            writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    async def _send_vpd2_event_sample(self, epoch: int, sub: dict[str, Any], record: dict[str, Any]) -> None:
        ch = self._event_channels.get(epoch)
        if ch is None or ch.get("writer") is None or sub["closed"]:
            return
        writer: asyncio.StreamWriter = ch["writer"]
        if writer.is_closing():
            return
        async with ch["lock"]:
            if sub["closed"] or writer.is_closing():
                return
            sub["sequence"] += 1
            meta = {
                **record,
                "stream_id": sub["stream_id"],
                "stream_epoch": sub["stream_epoch"],
                "delivery_sequence": sub["sequence"],
            }
            meta_bytes = json.dumps(meta, separators=(",", ":")).encode("utf-8")
            hdr = _VPD2_HEADER.pack(
                b"VPD2", 2, _VPD2_HEADER.size, len(meta_bytes), 0,
                bytes.fromhex(sub["stream_id"]), sub["stream_epoch"], sub["sequence"], 0, 0,
            )
            try:
                writer.write(hdr + meta_bytes)
                await writer.drain()
            except (ConnectionError, OSError):
                pass

    # =========================================================================
    # 8. Teleop (robot.teleop.v1) & teleop.sock Binary Protocol (VDRV / VDAK)
    # =========================================================================

    def _teleop_view(self, h: dict[str, Any]) -> dict[str, Any]:
        return {
            "teleop_id": h["teleop_id"],
            "phase": h["phase"],
            "reason": h["reason"],
            "last_seq": h["last_seq"],
            "limits": {"max_hz": h["max_hz"]},
        }

    def _end_teleop(self, h: dict[str, Any], reason: str) -> None:
        if h["phase"] == "ENDED":
            return
        h["phase"] = "ENDED"
        h["reason"] = reason
        w = h.get("writer")
        if w is not None and not w.is_closing():
            w.close()

    def _on_teleop_preempted(self, reason: str) -> None:
        for h in list(self._teleop_sessions.values()):
            if h["phase"] != "ENDED":
                self._end_teleop(h, reason)

    def _teleop_acquire(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("robot.teleop.v1")
        if not self.device.teleop_available:
            raise _SimError("CAPABILITY_UNAVAILABLE", "teleop service unavailable")
        if self.device.teleop_manual_active:
            raise _SimError("TELEOP_BUSY", "manual controller owns teleop")
        if not self.device.is_standing_ready():
            raise _SimError("POSTURE_NOT_READY", "fresh standing posture is required")
        if any(h["phase"] != "ENDED" for h in self._teleop_sessions.values()):
            raise _SimError("TELEOP_BUSY", "run already has an active teleop handle")
        for op in self._operations.values():
            if op["state"] == "running" and (
                op["method"] in ("motion.stand", "motion.lie_down")
                or (op["method"] == "action.play" and op["arguments"].get("components") != "visual")
            ):
                raise _SimError("TELEOP_BUSY", "teleop conflicts with active body motion")

        task_id = params.get("task_id", "")
        if task_id and task_id in self._cancelled_tasks:
            raise _SimError("TASK_CANCELLED", "task has been cancelled")

        max_hz = float(self.device.teleop_max_hz)
        if not math.isfinite(max_hz) or max_hz < 10.0 or max_hz > 50.0:
            raise _SimError("BAD_REQUEST", "invalid teleop max_hz limit")

        tid = uuid.uuid4().hex
        handle = {
            "teleop_id": tid,
            "task_id": task_id,
            "phase": "ACTIVE",
            "reason": "",
            "last_seq": 0,
            "max_hz": max_hz,
            "attached": False,
            "writer": None,
            "rate_tokens": 2.0,
            "rate_refill": None,
            "last_nonzero": False,
            "bad_streak": 0,
            "frames": [],
        }
        self._teleop_sessions[tid] = handle
        self.audit.teleop_sessions[tid] = handle
        return self._teleop_view(handle)

    def _teleop_state(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("robot.teleop.v1")
        h = self._teleop_sessions.get(params.get("teleop_id", ""))
        if h is None:
            raise _SimError("TELEOP_ENDED", "unknown teleop handle")
        return self._teleop_view(h)

    def _teleop_release(self, params: dict[str, Any]) -> dict[str, Any]:
        self._require_cap("robot.teleop.v1")
        h = self._teleop_sessions.get(params.get("teleop_id", ""))
        if h is None:
            raise _SimError("TELEOP_ENDED", "unknown teleop handle")
        self._end_teleop(h, h["reason"] or "released")
        return self._teleop_view(h)

    async def _handle_teleop_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        handle: dict[str, Any] | None = None
        try:
            line = await asyncio.wait_for(reader.readline(), timeout=5.0)
            if not line:
                return
            req = json.loads(line.decode("utf-8"))
            if req.get("method") != "teleop.attach":
                writer.write((json.dumps({"ok": False, "error": {"code": "BAD_REQUEST", "message": "expected teleop.attach"}}) + "\n").encode())
                await writer.drain()
                return
            try:
                self._require_cap("robot.teleop.v1")
            except _SimError as exc:
                writer.write((json.dumps({"ok": False, "error": {"code": exc.code, "message": exc.message}}) + "\n").encode())
                await writer.drain()
                return

            tid = (req.get("params") or {}).get("teleop_id", "")
            h = self._teleop_sessions.get(tid)
            if h is None or h["phase"] != "ACTIVE" or h["attached"]:
                code = "TELEOP_PREEMPTED" if (h and h["reason"] == "manual_override") else "TELEOP_ENDED"
                writer.write((json.dumps({"ok": False, "error": {"code": code, "message": "teleop handle unavailable for attach"}}) + "\n").encode())
                await writer.drain()
                return

            h["attached"] = True
            h["writer"] = writer
            handle = h
            writer.write((json.dumps({"ok": True, "result": {"attached": True}}) + "\n").encode())
            await writer.drain()

            hdr_struct = struct.Struct("!4sQI")
            vec_struct = struct.Struct("!fff")
            ack_struct = struct.Struct("!4sQII")
            last_frame_at = time.monotonic()
            last_nonzero_at = last_frame_at
            zero_since: float | None = last_frame_at
            auto_zeroed = False
            last_vel = (0.0, 0.0, 0.0)
            poll_step = max(0.02, min(0.05, self.teleop_zero_timeout_s / 4.0))

            while h["phase"] == "ACTIVE":
                try:
                    raw = await asyncio.wait_for(reader.readexactly(28), timeout=poll_step)
                except asyncio.TimeoutError:
                    now_wd = time.monotonic()
                    silence = now_wd - last_frame_at
                    if silence >= self.teleop_disconnect_timeout_s:
                        self._end_teleop(h, "disconnected")
                        self.audit.record_event("teleop", f"teleop {tid[:8]} disconnected (silence {silence:.2f}s)")
                        break
                    if silence >= self.teleop_zero_timeout_s and h["last_nonzero"] and not auto_zeroed:
                        auto_zeroed = True
                        h["last_nonzero"] = False
                        last_vel = (0.0, 0.0, 0.0)
                        zero_since = now_wd
                        h["frames"].append({"seq": h["last_seq"], "vx": 0.0, "vy": 0.0, "wz": 0.0, "ts_ns": now_ns(), "auto_zero": True})
                        self.audit.record_event("teleop", f"teleop {tid[:8]} auto-zero after {silence:.2f}s silence")
                    if zero_since is not None and (now_wd - zero_since) >= self.teleop_idle_release_s:
                        self._end_teleop(h, "idle_timeout")
                        self.audit.record_event("teleop", f"teleop {tid[:8]} released (idle_timeout)")
                        break
                    continue
                except (asyncio.IncompleteReadError, ConnectionError, OSError):
                    break
                tag, seq, size = hdr_struct.unpack(raw[:16])
                vx, vy, wz = vec_struct.unpack(raw[16:28])

                status = 0
                if tag != b"VDRV" or size != 12:
                    status = 1  # BAD_FRAME
                elif h["phase"] != "ACTIVE":
                    if h["reason"] == "manual_override":
                        status = 2  # TELEOP_PREEMPTED
                    elif h["reason"] == "app_agent_unavailable":
                        status = 4  # CAPABILITY_UNAVAILABLE
                    elif h["reason"] == "run_revoked":
                        status = 5  # RUN_REVOKED
                    else:
                        status = 3  # TELEOP_ENDED
                elif not self.device.is_standing_ready():
                    self._end_teleop(h, "posture_not_ready")
                    status = 3  # TELEOP_ENDED
                elif seq <= h["last_seq"] or not all(math.isfinite(v) for v in (vx, vy, wz)) or math.hypot(vx, vy) > 1.0 + 1e-6 or abs(wz) > 1.0 + 1e-6:
                    status = 1  # BAD_FRAME
                else:
                    vx = 0.0 if abs(vx) < 0.12 else float(vx)
                    vy = 0.0 if abs(vy) < 0.12 else float(vy)
                    wz = 0.0 if abs(wz) < 0.12 else float(wz)
                    is_zero = (vx == 0.0 and vy == 0.0 and wz == 0.0)
                    now = time.monotonic()
                    if h["rate_refill"] is not None:
                        dt = now - h["rate_refill"]
                        if dt > 0:
                            h["rate_tokens"] = min(2.0, h["rate_tokens"] + dt * h["max_hz"])
                    h["rate_refill"] = now
                    stop_exempt = is_zero and h["last_nonzero"]
                    if not stop_exempt:
                        if h["rate_tokens"] < 1.0:
                            status = 6  # RATE_LIMITED
                        else:
                            h["rate_tokens"] -= 1.0
                    if status == 0:
                        step_dt = max(0.01, min(0.25, now - last_frame_at))
                        last_frame_at = now
                        auto_zeroed = False
                        if is_zero:
                            if zero_since is None:
                                zero_since = now
                        else:
                            last_nonzero_at = now
                            zero_since = None
                        h["last_seq"] = seq
                        h["last_nonzero"] = not is_zero
                        h["bad_streak"] = 0
                        last_vel = (vx, vy, wz)
                        h["frames"].append({"seq": seq, "vx": vx, "vy": vy, "wz": wz, "ts_ns": now_ns()})
                        if not is_zero:
                            self.device.apply_teleop_step(vx, vy, wz, step_dt)

                if status == 1:
                    h["bad_streak"] += 1
                writer.write(ack_struct.pack(b"VDAK", seq, 4, status))
                await writer.drain()
                if status in (2, 3, 4, 5) or h["bad_streak"] >= 5:
                    if h["bad_streak"] >= 5:
                        self._end_teleop(h, "disconnected")
                    break
        except (asyncio.TimeoutError, ConnectionError, OSError, json.JSONDecodeError):
            pass
        finally:
            if handle is not None and handle["phase"] == "ACTIVE":
                self._end_teleop(handle, "disconnected")
            if not writer.is_closing():
                writer.close()
            try:
                await writer.wait_closed()
            except OSError:
                pass

    # =========================================================================
    # 9. Phase 2: Structured Audit Report & Web Preview Live Snapshot
    # =========================================================================

    def build_report(self, *, detailed: bool = False) -> dict[str, Any]:
        """Export aggregate evidence by default. Only local opt-in includes event content."""
        summary = {
            "studio_report_version": 1,
            "detail": "full" if detailed else "summary",
            "app_id": self.app_id,
            "app_version": self.app_version,
            "ready_called": self.audit.ready_called,
            "warning_count": len(self.audit.warnings),
            "assertions_passed": self.assertions_passed,
            "counts": {
                "operations": len(self.audit.operations),
                "speeches": len(self.audit.speeches),
                "cancelled_tasks": len(self.audit.cancelled_tasks),
                "pcm_sessions": len(self.audit.pcm_sessions),
                "file_playbacks": len(self.audit.file_playbacks),
                "screen_contents": len(self.audit.screen_contents),
                "video_playbacks": len(self.audit.video_playbacks),
                "teleop_sessions": len(self.audit.teleop_sessions),
                "timeline_events": len(self.audit.timeline),
            },
        }
        if not detailed:
            return summary
        return {
            **summary,
            "run_id": self.run_id,
            "resource_profile": self.resource_profile or None,
            "warnings": list(self.audit.warnings),
            "speeches": list(self.audit.speeches),
            "operations": [
                {"method": op["method"], "arguments": op["arguments"], "state": op["state"], "task_id": op["task_id"]}
                for op in self.audit.operations
            ],
            "robot_pose": dict(self.device.robot_pose),
            "pose_history_len": len(self.device.pose_history),
            "timeline": list(self.audit.timeline[-100:]),
        }

    def ui_snapshot(self) -> dict[str, Any]:
        """Return compact real-time hardware & sensor snapshot for simulator/web_preview."""
        bat = (self.device.get_state_record("sensor.bms_state.v1") or {}).get("value", {})
        mot = (self.device.get_state_record("motion.state.v1") or {}).get("value", {})
        posture = mot.get("posture", {}).get("value", {})
        active_screen = self._screen_contents.get(self._active_screen_id) if self._active_screen_id else None
        active_video = self._video_playbacks.get(self._active_video_id) if self._active_video_id else None
        return {
            "app_id": self.app_id,
            "run_id": self.run_id,
            "ready_called": self.audit.ready_called,
            "battery": {
                "soc_percent": bat.get("soc_percent"),
                "charge_state": bat.get("charge_state"),
                "voltage_mv": bat.get("voltage_mv"),
            },
            "posture": posture.get("posture", "STANDING"),
            "motion": posture.get("motion", "IDLE"),
            "ear_light": dict(self.device.active_ear_light),
            "action": dict(self.device.active_action) if self.device.active_action else None,
            "expression": dict(self.device.active_expression) if self.device.active_expression else None,
            "head": dict(self.device.active_head),
            "last_tts": self.audit.speeches[-1] if self.audit.speeches else None,
            "screen": {
                "covered": self.device.screen_covered,
                "has_image": self.device.current_screen_image is not None,
                "content": active_screen,
                "video": active_video,
            },
            "usb_mounted": self.device.usb_root is not None,
            "depth": {
                "distance_mm": self.device.default_depth_mm,
                "calibrated": self.device.default_depth_calibration is not None,
            },
            "robot_pose": dict(self.device.robot_pose),
            "pose_history": list(self.device.pose_history[-120:]),
            "warnings": list(self.audit.warnings),
            "timeline": list(self.audit.timeline[-60:]),
        }
