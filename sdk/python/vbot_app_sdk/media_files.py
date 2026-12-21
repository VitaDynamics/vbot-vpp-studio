"""Typed removable storage and platform-decoded audio file playback."""
from __future__ import annotations
import asyncio
import base64
from dataclasses import asdict, dataclass
from pathlib import Path
import uuid
from . import _transport
from .runtime import AppError, CallContext


@dataclass(frozen=True)
class UsbVolume:
    state: str
    generation: str
    revision: int
    volume_id: str
    readonly: bool = True


@dataclass(frozen=True)
class UsbFileRef:
    generation: str
    path: str
    version: str
    kind: str = "usb"


@dataclass(frozen=True)
class UsbEntry:
    name: str
    path: str
    is_directory: bool
    size_bytes: int
    file: UsbFileRef

    @property
    def is_regular_file(self) -> bool:
        return not self.is_directory


class UsbStorage:
    def __init__(self, robot):
        self._robot = robot

    async def snapshot(self) -> UsbVolume:
        return UsbVolume(**await self._robot.call("storage.usb.snapshot", {}, CallContext.new(), timeout=5))

    async def read(self, file: UsbFileRef, *, offset: int = 0, size: int = 32768) -> bytes:
        """Read up to 32 KiB at offset; an empty result means EOF."""
        if not isinstance(file, UsbFileRef) or type(offset) is not int or offset < 0 or type(size) is not int or not 1 <= size <= 32768:
            raise AppError("BAD_REQUEST", "expected a USB file reference and a valid read range")
        result = await self._robot.call("storage.usb.read", {
            "file": asdict(file), "offset": offset, "size": size,
        }, CallContext.new(), timeout=5)
        return base64.b64decode(result["data"], validate=True)

    async def iter_bytes(self, file: UsbFileRef):
        """Iterate file contents without pinning a removable volume between reads."""
        offset = 0
        while chunk := await self.read(file, offset=offset):
            yield chunk
            offset += len(chunk)

    async def watch(self):
        """Yield the initial mount, remounts and directory revisions; never mounts a drive."""
        previous = None
        while True:
            try:
                current = await self.snapshot()
            except AppError as error:
                if error.code != "BROKER_UNAVAILABLE":
                    raise
                await asyncio.sleep(1)
                continue
            if current != previous:
                previous = current
                yield current
            await asyncio.sleep(0.25)

    async def list_files(self, volume: UsbVolume, *, recursive: bool = False):
        """Incrementally enumerate a mount; old references fail after unplug.

        Directories and regular files are returned, symlinks are excluded.
        Pagination bounds work per request, not the number of songs.
        """
        directories = [""]
        while directories:
            directory, cursor = directories.pop(), ""
            while True:
                page = await self._robot.call("storage.usb.list", {
                    "generation": volume.generation, "directory": directory, "cursor": cursor,
                }, CallContext.new(), timeout=10)
                for value in page["entries"]:
                    entry = UsbEntry(**{**value, "file": UsbFileRef(**value["file"])})
                    if recursive and entry.is_directory:
                        directories.append(entry.path)
                    yield entry
                cursor = page["cursor"]
                if not cursor:
                    break


class Storage:
    def __init__(self, robot):
        self.usb = UsbStorage(robot)


@dataclass(frozen=True)
class FilePlaybackState:
    playback_id: str
    state: str
    version: int
    position_ms: int | None
    duration_ms: int | None
    pending: str
    error: dict | None
    pause_reason: str = ""
    focus_generation: int = 0
    source_format: str | None = None
    output_started: bool = False

    @property
    def terminal(self) -> bool:
        return self.state in ("completed", "stopped", "failed")


class FilePlayback:
    """A run-owned handle, stable across pause, resume and seek.

    MP3/FLAC/non-target WAV are completely converted before output starts.
    Maximum decoded duration is 600 seconds. Positions use confirmed output,
    with the existing PCM frame resolution (20 ms), not submitted byte counts.
    Stop waits for cleanup; failed cleanup is surfaced, never reported stopped.
    A newer App play/resume pauses this handle with pause_reason="focus_lost".
    It never resumes automatically; call resume() to request playback again.
    """
    def __init__(self, robot, playback_id: str, initial_state: FilePlaybackState | None = None):
        self._robot, self.playback_id = robot, playback_id
        self.initial_state = initial_state

    async def _call(self, method: str, **params) -> FilePlaybackState:
        result = await self._robot.call("audio.file." + method,
            {"playback_id": self.playback_id, **params}, CallContext.new(), timeout=10)
        return FilePlaybackState(**result)

    async def state(self) -> FilePlaybackState:
        return await self._call("state")

    async def _settled(self, timeout=15) -> FilePlaybackState:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            state = await self.state()
            if state.state == "cleanup_failed":
                raise AppError("CLEANUP_PENDING", "audio cleanup is not confirmed")
            if not state.pending:
                return state
            if asyncio.get_running_loop().time() >= deadline:
                raise AppError("PLAYBACK_TIMEOUT", "playback operation has not settled")
            await asyncio.sleep(0.05)

    async def pause(self) -> FilePlaybackState:
        await self._call("pause")
        return await self._settled()

    async def resume(self) -> FilePlaybackState:
        await self._call("resume")
        return await self._settled()

    async def seek(self, position_ms: int) -> FilePlaybackState:
        if type(position_ms) is not int or position_ms < 0:
            raise AppError("INVALID_POSITION", "position_ms must be a nonnegative integer")
        await self._call("seek", position_ms=position_ms)
        return await self._settled()

    async def stop(self) -> FilePlaybackState:
        await self._call("stop")
        return await self._settled()

    async def wait_started(self, *, timeout: float = 70) -> FilePlaybackState:
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            state = await self.state()
            if state.state == "paused" and state.pause_reason == "focus_lost":
                raise AppError("AUDIO_FOCUS_LOST", "a newer media request paused this playback")
            if state.state == "failed":
                error = state.error or {}
                raise AppError(error.get("code", "PLAYBACK_FAILED"), error.get("message", "playback failed"))
            if state.state == "cleanup_failed":
                raise AppError("CLEANUP_PENDING", "audio cleanup is not confirmed")
            user_paused = state.state == "paused" and state.pause_reason == "user" and not state.pending
            if state.state == "playing" or (state.output_started and (user_paused or state.terminal)):
                return state
            if state.terminal:
                raise AppError("PLAYBACK_NOT_STARTED", "playback ended before audio output started")
            if asyncio.get_running_loop().time() >= deadline:
                raise AppError("PLAYBACK_TIMEOUT", "file playback did not start")
            await asyncio.sleep(0.05)

    async def play_next_if_uninterrupted(self, source: str | Path | UsbFileRef, *,
                                         playback_id: str | None = None) -> "FilePlayback":
        """Start a successor after a natural end if no newer media request was accepted."""
        return await _start_file(self._robot, source, playback_id, self.playback_id)

    async def finished(self) -> FilePlaybackState:
        while True:
            state = await self.state()
            if state.terminal:
                return state
            if state.state == "cleanup_failed":
                raise AppError("CLEANUP_PENDING", "audio cleanup is not confirmed")
            await asyncio.sleep(0.1)


async def play_file(robot, source: str | Path | UsbFileRef, *, playback_id: str | None = None) -> FilePlayback:
    return await _start_file(robot, source, playback_id, None)


async def _start_file(robot, source, playback_id, after):
    reference = asdict(source) if isinstance(source, UsbFileRef) else {"kind": "app", "path": _transport.media_path(robot.runtime, source)}
    identity = playback_id or uuid.uuid4().hex
    if len(identity) != 32 or any(c not in "0123456789abcdef" for c in identity):
        raise AppError("BAD_REQUEST", "playback_id must be a 32-character hexadecimal identity")
    params = {"playback_id": identity, "source": reference}
    method = "audio.file.play"
    if after is not None:
        method = "audio.file.continue"
        params["after"] = after
    result = await robot.call(method, params, CallContext.new(), timeout=5)
    return FilePlayback(robot, identity, FilePlaybackState(**result))
