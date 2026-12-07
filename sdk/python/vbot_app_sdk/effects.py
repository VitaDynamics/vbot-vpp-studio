"""Run-owned robot operations. Long waits remain in the Python caller."""

from __future__ import annotations

import asyncio
import uuid

from .runtime import AppError


class Operation:
    def __init__(self, robot, task_id, operation_id, context):
        self.robot, self.task_id = robot, task_id
        self.operation_id, self.context = operation_id, context

    async def _call(self, method):
        return await self.robot.call(method, {
            "task_id": self.task_id, "operation_id": self.operation_id,
        }, self.context, timeout=5)

    async def status(self):
        return await self._call("operation.status")

    async def wait(self, timeout=605):
        deadline = asyncio.get_running_loop().time() + timeout
        while True:
            result = await self.status()
            if result["state"] in ("completed", "cancelled"):
                return result
            if result["state"] == "failed":
                raise AppError("OPERATION_FAILED", "robot operation failed", task_id=self.task_id)
            if asyncio.get_running_loop().time() >= deadline:
                raise AppError("OPERATION_TIMEOUT", "robot operation did not finish", task_id=self.task_id)
            await asyncio.sleep(0.1)

    async def cancel(self, timeout=8):
        await self._call("operation.cancel")
        return await self.wait(timeout)


class Effects:
    def __init__(self, robot, prefix):
        self.robot, self.prefix = robot, prefix

    async def start(self, method, task_id, context, arguments, operation_id=None):
        identity = operation_id or uuid.uuid4().hex
        await self.robot.call("operation.start", {
            "task_id": task_id, "operation_id": identity,
            "method": self.prefix + "." + method, "arguments": arguments,
        }, context, timeout=5)
        return Operation(self.robot, task_id, identity, context)


class Actions(Effects):
    async def list(self, context):
        return (await self.robot.capabilities(context))["actions"]

    async def play(self, name, task_id, context, *, components="all", repeat_for_ms=None, operation_id=None):
        arguments = {
            "name": name, "components": components,
        }
        if repeat_for_ms is not None:
            arguments["repeat_for_ms"] = repeat_for_ms
        return await self.start("play", task_id, context, arguments, operation_id)


class Expression(Effects):
    async def list(self, context):
        items = (await self.robot.capabilities(context))["expressions"]
        return [{"name": item["name"]} for item in items if isinstance(item, dict) and "name" in item]

    async def show(self, expression, task_id, context, *, duration_ms=10000, operation_id=None):
        if not isinstance(expression, str) or not expression.strip():
            raise AppError(
                "BAD_REQUEST",
                "expression must be a non-empty preset name from robot.expression.list()",
                task_id=task_id,
            )
        return await self.start("show", task_id, context, {
            "expression": expression, "duration_ms": duration_ms,
        }, operation_id)


class EarLight(Effects):
    async def set(self, task_id, context, *, red, green, blue, brightness=255,
                  speed=1, mode="FIXEDCOLOR", duration_ms=10000, operation_id=None):
        return await self.start("set", task_id, context, {
            "red": red, "green": green, "blue": blue, "brightness": brightness,
            "speed": speed, "mode": mode, "duration_ms": duration_ms,
        }, operation_id)


class Motion(Effects):
    async def stand(self, task_id, context, *, operation_id=None):
        return await self.start("stand", task_id, context, {}, operation_id)

    async def lie_down(self, task_id, context, *, operation_id=None):
        return await self.start("lie_down", task_id, context, {}, operation_id)

    async def head(self, pitch, yaw, task_id, context, *, duration_ms=1000, operation_id=None):
        return await self.start("head", task_id, context, {
            "pitch": pitch, "yaw": yaw, "duration_ms": duration_ms,
        }, operation_id)
