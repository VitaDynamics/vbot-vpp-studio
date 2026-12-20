"""Private run-scoped IPC between the VPP app sandbox and the host platform."""

from __future__ import annotations

import asyncio
import json
import struct
from dataclasses import dataclass

from . import _transport
from .runtime import AppError, CallContext, Runtime
from .effects import Actions, Expression, EarLight, Motion


async def _with_timeout(awaitable, timeout):
    # Python 3.10 wait_for can consume external cancellation when the inner
    # task completes concurrently. Keep cancellation owned by this caller.
    task = asyncio.create_task(awaitable)
    try:
        done, _ = await asyncio.wait({task}, timeout=timeout)
        if not done:
            raise asyncio.TimeoutError
        return task.result()
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class Robot:
    def __init__(self, runtime: Runtime):
        self.runtime = runtime
        self._sessions = {}
        self.actions = Actions(self, "action")
        self.expression = Expression(self, "expression")
        self.ear_light = EarLight(self, "ear_light")
        self.motion = Motion(self, "motion")
        from .teleop import Teleop
        self.teleop = Teleop(self)
        from .data import DeviceData, Streams
        self.data = DeviceData(self)
        self.streams = Streams(self)
        from .device import attach
        attach(self)
        from .media_files import Storage
        from .screen import Screen
        from .video import Video
        self.storage = Storage(self)
        self.screen = Screen(self)
        self.video = Video(self)

    async def capabilities(self, context):
        result = await self.call("capabilities", {}, context, timeout=5)
        if isinstance(result, dict) and isinstance(result.get("expressions"), list):
            result = dict(result)
            result["expressions"] = [
                {"name": item["name"]}
                for item in result["expressions"]
                if isinstance(item, dict) and isinstance(item.get("name"), str)
            ]
        return result

    async def watch_input(self, task_id, context):
        deadline = asyncio.get_running_loop().time() + 5
        while True:
            result = await self.call("task.watch_input", {"task_id": task_id}, context, timeout=5)
            if result.get("ready"):
                return result
            if asyncio.get_running_loop().time() >= deadline:
                raise AppError("INPUT_NOT_READY", "admitted-input observation is not ready")
            await asyncio.sleep(0.1)

    async def input_state(self, context):
        return await self.call("input.state", {}, context, timeout=5)

    async def call(self, method: str, params: dict, ctx: CallContext, *, timeout: float = 30):
        async def invoke():
            endpoint = self.runtime.data_control_socket if method.startswith(("data.", "streams.")) else self.runtime.broker_socket
            if method in ("streams.close", "streams.state", "streams.events", "data.events_close") or method.startswith("data.task_"):
                endpoint = self.runtime.data_control_socket.with_name("data-urgent.sock")
            video_control = method.startswith("video.file.") and method != "video.file.play"
            if video_control or method in ("teleop.release", "teleop.state", "task.cancel", "operation.cancel", "operation.status", "audio.state") or (method.startswith("screen.") and method not in ("screen.show_image", "screen.show_slideshow", "screen.stage_playlist")) or (method.startswith("audio.file.") and method not in ("audio.file.play", "audio.file.continue")):
                endpoint = self.runtime.broker_socket.with_name("broker-urgent.sock")
            reader, writer = await _transport.connect(self.runtime, endpoint, limit=65537)
            try:
                value = {"broker_api_version": 2, "run_id": self.runtime.run_id,
                         "invocation_id": ctx.invocation_id, "method": method, "params": params}
                content = (json.dumps(value, separators=(",", ":"), allow_nan=False) + "\n").encode()
                if len(content) > 65536:
                    raise AppError("REQUEST_TOO_LARGE", "Broker request exceeds size limit")
                writer.write(content)
                await writer.drain()
                line = await reader.readline()
                if not line.endswith(b"\n") or len(line) > 65536:
                    raise AppError("BROKER_PROTOCOL", "invalid Broker response")
                response = json.loads(line)
                if type(response.get("ok")) is not bool:
                    raise AppError("BROKER_PROTOCOL", "invalid Broker result")
                if not response["ok"]:
                    error = response.get("error", {})
                    raise AppError(error.get("code", "BROKER_FAILED"), error.get("message", "Broker failed"),
                                   retryable=error.get("retryable", False), task_id=params.get("task_id"),
                                   **{key: error.get(key) for key in
                                      ("scope", "recovery", "stream_id", "capability", "run_id", "retry_after_ms")})
                return response["result"]
            finally:
                writer.close()
                await writer.wait_closed()

        try:
            return await _with_timeout(invoke(), timeout)
        except (OSError, ValueError, asyncio.TimeoutError) as error:
            raise AppError("BROKER_UNAVAILABLE", "Broker request failed or timed out", retryable=True,
                           task_id=params.get("task_id")) from error

    async def speak(self, task_id, text, ctx):
        result = await self.call("tts.speak", {"task_id": task_id, "text": text}, ctx, timeout=22)
        if result.get("state") != "played":
            raise AppError("INTRO_FAILED", "intro did not complete playback", task_id=task_id)
        return result

    async def open_audio(self, task_id, samples, ctx):
        result = await self.call("audio.open", {"task_id": task_id, "sample_rate": 16000,
                                                "channels": 1, "sample_format": "s16le", "samples": samples}, ctx)
        if result.get("state") != "prepared" or not isinstance(result.get("session_id"), str):
            raise AppError("AUDIO_NOT_READY", "audio session was not prepared", task_id=task_id)
        session = AudioSession(self, result["session_id"], ctx, task_id)
        self._sessions[session.session_id] = session
        return session

    async def cancel_task(self, task_id, ctx):
        result = await self.call("task.cancel", {"task_id": task_id}, ctx, timeout=8)
        if result.get("state") not in ("stopped", "played", "absent"):
            raise AppError("CLEANUP_PENDING", "audio stop has not been confirmed", retryable=True, task_id=task_id)
        for session in list(self._sessions.values()):
            if session.task_id == task_id:
                await session.close()
        return result


@dataclass(frozen=True)
class AudioFocusState:
    """Run/session-specific playback ownership; no automatic PCM replay.

    position_samples is confirmed output after release, or None when unknown.
    An App with a replayable source may explicitly open a new session to resume.
    """
    run_id: str
    session_id: str
    generation: int
    state: str
    reason: str
    error: dict | None
    position_samples: int | None


class AudioSession:
    def __init__(self, robot, session_id, ctx, task_id=None):
        self.robot, self.session_id, self.ctx = robot, session_id, ctx
        self.task_id = task_id
        self._reader = self._writer = None
        self._lock = asyncio.Lock()
        self._closed = False

    async def _connect(self):
        if self._writer is not None:
            return
        if self._closed:
            raise AppError("AUDIO_SEQUENCE", "PCM connection is closed")
        self._reader, self._writer = await _transport.connect(
            self.robot.runtime, self.robot.runtime.broker_socket.with_name("pcm.sock"), limit=65537)
        request = {"broker_api_version": 2, "run_id": self.robot.runtime.run_id,
                   "invocation_id": self.ctx.invocation_id, "method": "audio.attach",
                   "params": {"session_id": self.session_id}}
        self._writer.write(json.dumps(request, separators=(",", ":")).encode() + b"\n")
        await self._writer.drain()
        response = json.loads(await self._reader.readline())
        expected = {"state": "attached", "frame_bytes": 640, "protocol": "vpp-pcm-1"}
        if response.get("ok") is not True or response.get("result") != expected:
            raise AppError("AUDIO_NOT_READY", "PCM connection was not admitted")

    async def write(self, sequence, pcm):
        if type(sequence) is not int or not 1 <= sequence <= 30000 or len(pcm) != 640:
            raise AppError("INVALID_ARGUMENT", "PCM needs a sequence and exactly 640 bytes")

        async def send():
            async with self._lock:
                await self._connect()
                self._writer.write(struct.pack("!4sQI", b"VPCM", sequence, len(pcm)) + pcm)
                await self._writer.drain()
                magic, acknowledged, code = struct.unpack("!4sQI", await self._reader.readexactly(16))
                if magic != b"VPAK" or acknowledged != sequence or code != 0:
                    raise AppError("AUDIO_SEQUENCE", "PCM frame was not acknowledged")
        try:
            await _with_timeout(send(), 3)
        except asyncio.CancelledError:
            await self.close()
            raise
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError, AppError) as error:
            await self.close()
            if isinstance(error, AppError):
                raise
            raise AppError("BROKER_UNAVAILABLE", "PCM connection failed; automatic replay is disabled",
                           task_id=self.task_id) from error

    async def close(self):
        self._closed = True
        writer, self._writer = self._writer, None
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (OSError, asyncio.CancelledError):
                pass
        self.robot._sessions.pop(self.session_id, None)

    async def wait_playing(self):
        result = await self.robot.call("audio.wait_playing", {"session_id": self.session_id}, self.ctx, timeout=6)
        if result.get("state") != "playing":
            raise AppError("AUDIO_NOT_PLAYING", "actual playback start was not confirmed")

    async def state(self):
        return await self.robot.call("audio.state", {"session_id": self.session_id}, self.ctx, timeout=5)

    async def focus_state(self) -> AudioFocusState:
        state = await self.state()
        focus = state.get("focus")
        if focus is None:
            raise AppError("CAPABILITY_UNAVAILABLE", "platform does not provide audio.focus.v1")
        position = (state["last_played_sequence"] * 320
                    if state.get("has_last_played") and state.get("buffered_frames", 1) == 0 else None)
        return AudioFocusState(**focus, position_samples=position)

    async def watch_focus(self):
        """Yield initial and changed ownership; stop after confirmed release."""
        previous = None
        while True:
            state = await self.focus_state()
            if state != previous:
                yield state
                previous = state
            if state.state == "released":
                return
            await asyncio.sleep(0.1)

    async def finish(self, sequence):
        try:
            result = await self.robot.call("audio.finish", {"session_id": self.session_id, "last_sequence": sequence},
                                           self.ctx, timeout=8)
            if result.get("state") != "played":
                raise AppError("AUDIO_TERMINAL", "audio did not reach played")
        finally:
            await self.close()
