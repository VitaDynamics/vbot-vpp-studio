"""Recipe 01: Standalone & combined actions, expressions, ear light, random mix, head/posture, and input interrupt."""
import asyncio
import random
import uuid
from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot


async def run_show(robot: Robot, ctx: CallContext, duration_ms: int = 5000) -> dict:
    task_id = uuid.uuid4().hex
    caps = await robot.capabilities(ctx)
    init_in = await robot.watch_input(task_id, ctx)
    ops = []
    try:
        ops.append(await robot.ear_light.set(
            task_id, ctx, red=49, green=180, blue=255, brightness=220, speed=2.0,
            mode=caps["ear_light_modes"][0], duration_ms=duration_ms,
        ))
        if caps["expressions"]:
            ops.append(await robot.expression.show(caps["expressions"][0]["name"], task_id, ctx, duration_ms=duration_ms))
        if caps["actions"]:
            name = caps["actions"][0]["name"]
            try:
                ops.append(await robot.actions.play(name, task_id, ctx, components="motion", repeat_for_ms=duration_ms))
            except AppError as err:
                if err.code == "CAPABILITY_UNAVAILABLE":
                    ops.append(await robot.actions.play(name, task_id, ctx, components="motion"))
                else:
                    raise
        # Look down 0.1 rad with yaw centered. Negative pitch looks up.
        ops.append(await robot.motion.head(0.1, 0.0, task_id, ctx, duration_ms=1000))
        results = await asyncio.gather(*(op.wait(timeout=10) for op in ops))
        cur_in = await robot.input_state(CallContext.new())
        return {
            "task_id": task_id,
            "completed": len(results),
            "interrupted": cur_in.get("epoch") != init_in.get("epoch"),
        }
    finally:
        await robot.cancel_task(task_id, CallContext.new())


async def run_random_combo(robot: Robot, ctx: CallContext, count: int = 3, step_ms: int = 2500) -> list[dict]:
    """Randomly sample and freely mix standalone motion, expression presets, and ear-light effects."""
    caps = await robot.capabilities(ctx)
    action_names = [a["name"] for a in caps.get("actions", [])]
    expr_names = [e["name"] for e in caps.get("expressions", [])]
    ear_modes = caps.get("ear_light_modes") or ["FIXEDCOLOR"]
    selected = random.sample(action_names, k=min(count, len(action_names)))

    steps: list[dict] = []
    for action_name in selected:
        task_id = uuid.uuid4().hex
        expr_name = random.choice(expr_names) if expr_names else None
        mode = random.choice(ear_modes)
        rgb = (random.randint(40, 255), random.randint(40, 255), random.randint(40, 255))
        ops = []
        try:
            ops.append(await robot.actions.play(action_name, task_id, ctx, components="motion"))
            if expr_name is not None:
                ops.append(await robot.expression.show(expr_name, task_id, ctx, duration_ms=step_ms))
            ops.append(await robot.ear_light.set(
                task_id, ctx, red=rgb[0], green=rgb[1], blue=rgb[2],
                brightness=220, speed=2.0, mode=mode, duration_ms=step_ms,
            ))
            await asyncio.gather(*(op.wait(timeout=10) for op in ops))
            steps.append({"action": action_name, "expression": expr_name, "mode": mode})
        finally:
            await robot.cancel_task(task_id, CallContext.new())
    return steps
