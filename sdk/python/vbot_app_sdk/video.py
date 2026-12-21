"""Play a local video through the robot's display service."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from .media_files import UsbFileRef
from .runtime import AppError, CallContext
from .screen import _confirmation, _options, _source


@dataclass(frozen=True)
class VideoState:
    playback_id: str
    state: str
    position_ms: int
    duration_ms: int | None
    generation: int
    output_started: bool
    shown: bool
    has_audio: bool
    audio_state: str
    sync: str
    pause_reason: str | None
    pending: str | None
    display_state: str
    error: dict | None
    audio_codec: str | None = None
    dropped_frames: dict[str, int] = field(default_factory=dict)
    queue_free_frames: int = 0
    buffered_until_pts_ms: int = 0
    last_presented_pts_ms: int = 0


class VideoPlayback:
    def __init__(self, video: Video, playback_id: str):
        self._video = video
        self.playback_id = playback_id

    async def _call(self, operation, **params) -> VideoState:
        return VideoState(**await self._video._call(operation, {
            "playback_id": self.playback_id, **params,
        }))

    async def state(self) -> VideoState:
        return await self._call("state")

    async def pause(self) -> VideoState:
        return await self._call("pause")

    async def resume(self) -> VideoState:
        return await self._call("resume")

    async def seek(self, position_ms: int) -> VideoState:
        if type(position_ms) is not int or position_ms < 0:
            raise AppError("INVALID_POSITION", "Expected a nonnegative millisecond position")
        return await self._call("seek", position_ms=position_ms)

    async def stop(self) -> VideoState:
        return await self._call("stop")

    async def _wait(self, flag: str, unsuccessful: str, timeout: float | None) -> VideoState:
        loop = asyncio.get_running_loop()
        deadline = None if timeout is None else loop.time() + timeout
        while True:
            state = await _confirmation(self.state(), deadline, "Video confirmation is pending")
            if getattr(state, flag):
                return state
            if state.state in ("completed", "stopped", "failed"):
                reason = (state.error or {}).get("code", state.state)
                raise AppError(unsuccessful, f"Video ended before confirmation ({reason})")
            remaining = 0.05 if deadline is None else deadline - loop.time()
            if remaining <= 0:
                raise AppError("DISPLAY_TIMEOUT", "Video confirmation is pending", retryable=True)
            await asyncio.sleep(min(0.05, remaining))

    async def wait_started(self, *, timeout: float | None = None) -> VideoState:
        """Wait for the media clock to start, including when covered."""
        return await self._wait("output_started", "PLAYBACK_NOT_STARTED", timeout)

    async def wait_shown(self, *, timeout: float | None = None) -> VideoState:
        """Wait for the display's first page flip for this playback."""
        return await self._wait("shown", "DISPLAY_NOT_SHOWN", timeout)


class Video:
    def __init__(self, robot):
        self._robot = robot

    async def _call(self, operation, params):
        return await self._robot.call(f"video.file.{operation}", params, CallContext.new())

    async def play_file(self, source: str | Path | UsbFileRef, *,
                        playback_id: str | None = None, fit: str = "contain",
                        background: str = "#000000", audio: str = "auto",
                        on_covered: str = "continue") -> VideoPlayback:
        if not isinstance(source, (str, Path, UsbFileRef)):
            raise AppError("BAD_REQUEST", "Expected an app path or a UsbFileRef")
        if audio not in ("auto", "off", "required"):
            raise AppError("BAD_REQUEST", "Invalid video audio policy")
        options = _options(playback_id, fit, background, on_covered)
        options["playback_id"] = options.pop("content_id")
        await self._call("play", {"source": _source(source, self._robot.runtime), "audio": audio, **options})
        return VideoPlayback(self, options["playback_id"])
