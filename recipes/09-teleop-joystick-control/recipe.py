"""Recipe 09: Normalized Joystick Teleop (robot.teleop.v1)."""
from __future__ import annotations

import uuid
from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot


async def run_teleop_sequence(robot: Robot) -> dict:
    """Move forward, turn left, stop, and report final teleop state.

    Requires capability: robot.teleop.v1
    Robot must already be standing; acquisition never requests stand-up automatically.
    """
    task_id = uuid.uuid4().hex
    ctx = CallContext.new()
    try:
        async with robot.teleop.session(task_id, ctx) as teleop:
            await teleop.move_for(vx=0.5, duration_ms=1000)
            await teleop.move_for(wz=0.4, duration_ms=600)
            await teleop.stop()
            return await teleop.state()
    except AppError as exc:
        if exc.code in ("POSTURE_NOT_READY", "TELEOP_PREEMPTED", "TELEOP_BUSY"):
            return {"ok": False, "error": exc.code, "message": exc.message}
        raise
