"""Transport shared by SDK clients. Only Studio constructs a SimRuntime."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path

from .runtime import AppError, Runtime


@dataclass(frozen=True)
class SimRuntime(Runtime):
    ports: dict[str, int] = field(default_factory=dict)
    ipc_token: str = field(default="", repr=False)


async def connect(runtime: Runtime, endpoint: Path, **options):
    if not isinstance(runtime, SimRuntime) or not runtime.ports:
        return await asyncio.open_unix_connection(str(endpoint), **options)
    reader, writer = await asyncio.open_connection("127.0.0.1", runtime.ports[endpoint.name], **options)
    try:
        writer.write(bytes.fromhex(runtime.ipc_token))
        await writer.drain()
        return reader, writer
    except BaseException:
        writer.close()
        raise


def media_path(runtime: Runtime, source: str | Path) -> str:
    """Map simulated local resource/data paths back to the robot namespace."""
    if not isinstance(runtime, SimRuntime):
        return str(source)
    path = Path(source)
    for root, prefix in ((runtime.resources, "/app/resources"), (runtime.data, "/data")):
        if path.is_relative_to(root):
            return prefix + "/" + path.relative_to(root).as_posix()
    return path.as_posix()


async def upload_bytes(runtime: SimRuntime, content_id: str, index: int, source: bytes):
    reader, writer = await connect(runtime, runtime.broker_socket.with_name("image-input.sock"), limit=4096)
    try:
        header = {"content_id": content_id, "index": index, "size": len(source),
                  "sha256": hashlib.sha256(source).hexdigest()}
        writer.write(json.dumps(header).encode() + b"\n")
        writer.write(source)
        await writer.drain()
        try:
            result = json.loads(await reader.readline())
        except ValueError as exc:
            raise AppError("BROKER_PROTOCOL", "Invalid image snapshot receipt") from exc
        if result.get("ok") is not True:
            raise AppError(result.get("code", "IMAGE_UPLOAD_FAILED"), result.get("message", "Image snapshot failed"))
    finally:
        writer.close()
        await writer.wait_closed()
