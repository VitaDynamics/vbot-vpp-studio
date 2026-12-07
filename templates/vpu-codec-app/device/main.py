"""Template: receive H.265 frames via VPP SDK and decode via S100 hardware VPU helper."""
from __future__ import annotations

import asyncio
import json
import struct
from vbot_app_sdk import CallContext, Runtime, models
from vbot_app_sdk.broker import Robot


async def decode_h265_stream(robot: Robot, max_frames: int = 120) -> list[dict]:
    process = None
    stdout_task = stderr_task = None
    segments: list[dict] = []
    current_epoch = None

    async def start_decoder():
        nonlocal process, stdout_task, stderr_task
        process = await asyncio.create_subprocess_exec(
            "/app/device/codec_decode",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_task = asyncio.create_task(process.stdout.read())
        stderr_task = asyncio.create_task(process.stderr.read())

    async def finish_decoder():
        nonlocal process
        if process is None:
            return
        process.stdin.close()
        try:
            await process.stdin.wait_closed()
        except (ConnectionError, BrokenPipeError):
            pass
        await asyncio.wait_for(process.wait(), timeout=15)
        stdout, stderr = await stdout_task, await stderr_task
        text = stdout.decode(errors="replace")
        line = next((l for l in reversed(text.splitlines()) if l.startswith('{"decoded_frames"')), '{"decoded_frames":0,"failed":true}')
        entry = json.loads(line)
        entry.update(returncode=process.returncode, epoch=current_epoch, stderr=stderr.decode(errors="replace")[-1024:])
        segments.append(entry)
        process = None

    try:
        async with robot.camera.open_video(
            CallContext.new(), camera=models.Camera.LEFT, profile="quarter",
        ) as stream:
            for _ in range(max_frames):
                frame = await anext(stream)
                async with frame:
                    if frame.metadata.stream_epoch != current_epoch:
                        await finish_decoder()
                        current_epoch = frame.metadata.stream_epoch
                        await start_decoder()
                    process.stdin.write(struct.pack("!I", len(frame.payload)) + frame.payload)
                    await process.stdin.drain()
        await finish_decoder()
        return segments
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        if stdout_task and stderr_task:
            await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)


async def main() -> None:
    runtime = Runtime.from_env()
    robot = Robot(runtime)
    await runtime.ready()
    segments = await decode_h265_stream(robot, max_frames=120)
    (runtime.data / "decode_result.json").write_text(json.dumps({"segments": segments}, indent=2), encoding="utf-8")
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
