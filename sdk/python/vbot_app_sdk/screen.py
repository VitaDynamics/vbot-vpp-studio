"""Still images and slideshows displayed by the robot under platform arbitration."""
from __future__ import annotations

import array
import asyncio
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path
from typing import Literal
import re
import socket
import tempfile
import uuid

from . import _transport
from .broker import _with_timeout
from .media_files import UsbFileRef
from .runtime import AppError, CallContext

_MAX_UPLOAD = 8 * 1024 * 1024
_PLAYLIST_BATCH_BYTES = 48 * 1024
ImageSource = bytes | str | Path | UsbFileRef


@dataclass(frozen=True)
class SlideItem:
    source: ImageSource
    duration_ms: int | Literal["animation"] | None = None


@dataclass(frozen=True)
class Transition:
    type: str = "none"
    duration_ms: int = 500
    direction: str | None = None

    def _params(self) -> dict:
        if self.type not in ("none", "crossfade", "fade_black", "slide"):
            raise AppError("INVALID_TRANSITION", "Unsupported image transition")
        if type(self.duration_ms) is not int or not 200 <= self.duration_ms <= 1000:
            raise AppError("INVALID_TRANSITION", "Expected 200–1000 milliseconds")
        if self.type == "slide":
            if self.direction not in ("left", "right", "up", "down"):
                raise AppError("INVALID_TRANSITION", "A slide requires a direction")
            return asdict(self)
        if self.direction is not None:
            raise AppError("INVALID_TRANSITION", "Only a slide has a direction")
        return {"type": self.type, "duration_ms": self.duration_ms}


def _interval(value: int) -> int:
    if type(value) is not int or not 1000 <= value <= 3600000:
        raise AppError("INVALID_INTERVAL", "Expected 1000–3600000 milliseconds")
    return value


def _source(source: ImageSource, runtime) -> dict:
    if isinstance(source, bytes):
        if not source or len(source) > _MAX_UPLOAD:
            raise AppError("IMAGE_TOO_LARGE", "Expected 1 byte to 8 MiB")
        return {"kind": "bytes", "sha256": hashlib.sha256(source).hexdigest()}
    if isinstance(source, UsbFileRef):
        return asdict(source)
    if isinstance(source, (str, Path)):
        path = _transport.media_path(runtime, source)
        if not path.startswith(("/app/", "/data/")):
            raise AppError("INVALID_PATH", "Expected an image under /app or /data")
        return {"kind": "app", "path": path}
    raise AppError("BAD_REQUEST", "Expected image bytes, an app path or a UsbFileRef")


def _options(content_id, fit, background, on_covered):
    if fit not in ("contain", "cover") or on_covered not in ("continue", "pause"):
        raise AppError("BAD_REQUEST", "Invalid fit or cover policy")
    if not isinstance(background, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", background):
        raise AppError("BAD_REQUEST", "Expected background color #RRGGBB")
    if content_id is None:
        content_id = uuid.uuid4().hex
    if not isinstance(content_id, str) or not re.fullmatch(r"[0-9a-f]{32}", content_id):
        raise AppError("BAD_REQUEST", "Expected a 32-digit lowercase hexadecimal content ID")
    return {"content_id": content_id, "fit": fit,
            "background": background[1:].lower(), "on_covered": on_covered}


async def _confirmation(query, deadline, message):
    """Bound one status query by what remains of the caller's wait."""
    if deadline is None:
        return await query
    try:
        return await _with_timeout(query, max(0.0, deadline - asyncio.get_running_loop().time()))
    except asyncio.TimeoutError:
        raise AppError("DISPLAY_TIMEOUT", message, retryable=True) from None



@dataclass(frozen=True)
class ScreenState:
    content_id: str
    state: str
    shown: bool
    end_reason: str | None
    media_time_ms: int = 0
    index: int | None = None
    remaining_ms: int | None = None
    late_switch: int = 0
    skipped: int = 0
    display_state: str | None = None
    pause_reason: str | None = None
    generation: int = 1
    animated: bool = False
    frame_index: int | None = None
    loop_index: int | None = None
    error: dict[str, str] | None = None


class ScreenContent:
    def __init__(self, screen: Screen, content_id: str):
        self._screen = screen
        self.content_id = content_id

    async def state(self) -> ScreenState:
        return ScreenState(**await self._screen._call("state", {"content_id": self.content_id}))

    async def stop(self) -> ScreenState:
        return ScreenState(**await self._screen._call("stop", {"content_id": self.content_id}))

    async def wait_shown(self, *, timeout: float | None = None) -> ScreenState:
        """Return only after the display confirms a real page flip for this content."""
        loop = asyncio.get_running_loop()
        deadline = None if timeout is None else loop.time() + timeout
        while True:
            state = await _confirmation(self.state(), deadline, "Display confirmation is pending")
            if state.shown:
                return state
            if state.state in ("ended", "failed"):
                raise AppError("DISPLAY_NOT_SHOWN", state.end_reason or "Image did not reach the screen")
            remaining = 0.05 if deadline is None else deadline - loop.time()
            if remaining <= 0:
                raise AppError("DISPLAY_TIMEOUT", "Display confirmation is pending", retryable=True)
            await asyncio.sleep(min(0.05, remaining))


class Slideshow(ScreenContent):
    async def _control(self, method, **options) -> ScreenState:
        result = await self._screen._call(method, {"content_id": self.content_id, **options})
        return ScreenState(**result)

    async def pause(self) -> ScreenState:
        return await self._control("pause")

    async def resume(self) -> ScreenState:
        return await self._control("resume")

    async def next(self, *, immediate=False) -> ScreenState:
        return await self._control("next", immediate=immediate)

    async def previous(self, *, immediate=False) -> ScreenState:
        return await self._control("previous", immediate=immediate)

    async def go_to(self, index: int, *, immediate=False) -> ScreenState:
        """Select the zero-based index in the submitted list."""
        if type(index) is not int or index < 0:
            raise AppError("BAD_REQUEST", "Slideshow index must be a nonnegative integer")
        return await self._control("go_to", index=index, immediate=immediate)

    async def set_interval(self, interval_ms: int) -> ScreenState:
        return await self._control("set_interval", interval_ms=_interval(interval_ms))


class Screen:
    def __init__(self, robot):
        self._robot = robot
        self._upload_lock = asyncio.Lock()

    async def _call(self, method, params):
        return await self._robot.call("screen." + method, params, CallContext.new())

    async def show_image(
        self, source: bytes | str | Path | UsbFileRef, *,
        duration_ms: int | None = None, fit: str = "contain",
        background: str = "#000000", on_covered: str = "continue",
        content_id: str | None = None, transition: Transition | None = None,
        animation: str = "auto",
    ) -> ScreenContent:
        """Show JPEG, PNG, or declared GIF content for this run."""
        if animation not in ("auto", "loop", "once", "still"):
            raise AppError("BAD_REQUEST", "Unsupported animation mode")
        if duration_ms is not None and (
            type(duration_ms) is not int or not 1000 <= duration_ms <= 86400000
        ):
            raise AppError("INVALID_DURATION", "Expected 1000–86400000 milliseconds or None")
        args = _options(content_id, fit, background, on_covered)
        args.update(source=_source(source, self._robot.runtime), duration_ms=duration_ms or 0)
        if animation != "auto":
            args["animation"] = animation
        if transition is not None:
            if not isinstance(transition, Transition):
                raise AppError("BAD_REQUEST", "Expected a Transition")
            args["transition"] = transition._params()
        content_id = args["content_id"]
        if isinstance(source, bytes):
            async with self._upload_lock:
                await self._upload(content_id, 0, source)
                await self._call("show_image", args)
        else:
            await self._call("show_image", args)
        return ScreenContent(self, content_id)

    async def show_slideshow(
        self, slides: list[ImageSource | SlideItem] | tuple[ImageSource | SlideItem, ...],
        *, interval_ms: int = 5000, loop: bool = True, shuffle: bool = False,
        fit: str = "contain", background: str = "#000000",
        on_covered: str = "continue", content_id: str | None = None,
        transition: Transition | None = None,
        animation: str = "auto",
    ) -> Slideshow:
        """Display images and declared GIFs using the platform media clock."""
        if animation not in ("auto", "loop", "once", "still"):
            raise AppError("BAD_REQUEST", "Unsupported animation mode")
        if not isinstance(slides, (list, tuple)) or len(slides) > 1000:
            raise AppError("BAD_REQUEST", "Expected at most 1000 slideshow images")
        if not slides:
            raise AppError("SLIDESHOW_EMPTY", "Slideshow requires at least one image")
        if type(loop) is not bool or type(shuffle) is not bool:
            raise AppError("BAD_REQUEST", "Expected boolean loop and shuffle flags")
        args = _options(content_id, fit, background, on_covered)
        args.update(interval_ms=_interval(interval_ms), loop=loop, shuffle=shuffle)
        if animation != "auto":
            args["animation"] = animation
        if transition is not None:
            if not isinstance(transition, Transition):
                raise AppError("BAD_REQUEST", "Expected a Transition")
            args["transition"] = transition._params()
        refs, uploads = [], []
        for index, item in enumerate(slides):
            if not isinstance(item, SlideItem):
                item = SlideItem(item)
            ref = {"source": _source(item.source, self._robot.runtime)}
            if item.duration_ms is not None:
                ref["duration_ms"] = ("animation" if item.duration_ms == "animation"
                                      else _interval(item.duration_ms))
            still_interval = ref.get("duration_ms", interval_ms)
            if transition and transition.type != "none" and (
                still_interval != "animation" and transition.duration_ms * 2 > min(interval_ms, still_interval)
            ):
                raise AppError("INVALID_TRANSITION", "Transition exceeds half of the interval")
            refs.append(ref)
            if isinstance(item.source, bytes):
                uploads.append((index, item.source))
        if sum(len(data) for _, data in uploads) > 4 * _MAX_UPLOAD:
            raise AppError("IMAGE_TOO_LARGE", "Slideshow byte uploads exceed 32 MiB")
        args["slides"] = refs
        content_id = args["content_id"]
        async with self._upload_lock:
            if len(json.dumps(args)) > _PLAYLIST_BATCH_BYTES:
                args["slides"] = await self._stage_playlist(content_id, refs)
            for index, data in uploads:
                await self._upload(content_id, index, data)
            await self._call("show_slideshow", args)
        return Slideshow(self, content_id)

    async def _stage_playlist(self, content_id: str, refs: list[dict]) -> dict:
        batch, size, offset = [], 0, 0
        for slide in refs:
            encoded_size = len(json.dumps(slide)) + 2
            if encoded_size > _PLAYLIST_BATCH_BYTES:
                raise AppError("BAD_REQUEST", "A slideshow entry is too large")
            if size + encoded_size > _PLAYLIST_BATCH_BYTES:
                await self._call("stage_playlist", {
                    "content_id": content_id, "offset": offset, "slides": batch
                })
                offset += len(batch)
                batch, size = [], 0
            batch.append(slide)
            size += encoded_size
        await self._call("stage_playlist", {
            "content_id": content_id, "offset": offset, "slides": batch
        })
        canonical = json.dumps(refs, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":")).encode()
        return {"count": len(refs), "sha256": hashlib.sha256(canonical).hexdigest()}

    async def _upload(self, content_id: str, index: int, source: bytes) -> None:
        endpoint = self._robot.runtime.broker_socket.with_name("image-input.sock")

        async def submit():
            runtime = self._robot.runtime
            if isinstance(runtime, _transport.SimRuntime) and runtime.ports:
                return await _transport.upload_bytes(runtime, content_id, index, source)
            loop = asyncio.get_running_loop()
            with tempfile.NamedTemporaryFile(dir="/tmp") as image:
                image.write(source)
                image.flush()
                with open(image.name, "rb") as readonly, socket.socket(socket.AF_UNIX) as client:
                    client.setblocking(False)
                    await loop.sock_connect(client, str(endpoint))
                    await loop.sock_sendall(
                        client, json.dumps({"content_id": content_id, "index": index}).encode() + b"\n")
                    while True:
                        try:
                            client.sendmsg([b"F"], [(socket.SOL_SOCKET, socket.SCM_RIGHTS,
                                                    array.array("i", [readonly.fileno()]))])
                            break
                        except BlockingIOError:
                            await asyncio.sleep(0.005)
                    receipt = bytearray()
                    while not receipt.endswith(b"\n") and len(receipt) <= 4096:
                        data = await loop.sock_recv(client, 4097 - len(receipt))
                        if not data:
                            break
                        receipt.extend(data)
                    if not receipt.endswith(b"\n") or len(receipt) > 4096:
                        raise AppError("BROKER_PROTOCOL", "Invalid image snapshot receipt")
                    result = json.loads(receipt)
                    if result.get("ok") is not True:
                        raise AppError(result.get("code", "IMAGE_UPLOAD_FAILED"),
                                       result.get("message", "Image snapshot failed"))

        try:
            await asyncio.wait_for(submit(), timeout=5)
        except FileNotFoundError as error:
            raise AppError("CAPABILITY_UNAVAILABLE", "Image staging endpoint is unavailable") from error
        except (OSError, asyncio.TimeoutError) as error:
            raise AppError("IMAGE_UPLOAD_FAILED", "Cannot transfer the image snapshot") from error
