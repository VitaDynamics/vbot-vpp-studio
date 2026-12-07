"""Recipe 02: TTS intro + 16 kHz mono s16LE PCM streaming with AudioFocus observation."""
import asyncio
import math
import uuid
from vbot_app_sdk import CallContext
from vbot_app_sdk.broker import Robot


async def speak_and_stream_pcm(robot: Robot, pcm_bytes: bytes, ctx: CallContext, intro: str = "开始播放") -> dict:
    task_id = uuid.uuid4().hex
    samples = len(pcm_bytes) // 2
    session = started = None
    try:
        await robot.speak(task_id, intro, ctx)
        session = await robot.open_audio(task_id, samples, ctx)
        started = asyncio.create_task(session.wait_playing())
        seq = 0
        for offset in range(0, len(pcm_bytes), 640):
            seq += 1
            frame = pcm_bytes[offset:offset + 640].ljust(640, b"\x00")
            await session.write(seq, frame)
        await started
        focus = await session.focus_state()
        assert seq == math.ceil(samples / 320)
        await session.finish(seq)
        return {"task_id": task_id, "frames": seq, "focus_state": focus.state}
    finally:
        if started is not None:
            started.cancel()
            await asyncio.gather(started, return_exceptions=True)
        if session is not None:
            await session.close()
        await robot.cancel_task(task_id, CallContext.new())
