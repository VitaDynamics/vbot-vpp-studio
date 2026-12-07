"""Device + Agent (MCP + Skill) starter application."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from vbot_app_sdk import CallContext, Runtime
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.mcp_server import serve
from vbot_app_sdk.runtime import read_json

CONTRACT_PATH = Path(__file__).resolve().parent.parent / "contracts" / "mcp-tools.json"
TOOLS = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))["tools"]


class Application:
    def __init__(self, runtime: Runtime, robot: Robot):
        self.runtime = runtime
        self.robot = robot
        self.task_id: str | None = None
        self.operation = None

    def info(self, _arguments: dict, _context: CallContext) -> dict:
        about = read_json(self.runtime.resources / "about.json", 4096)
        return {
            "app_id": self.runtime.app_id,
            "app_version": self.runtime.app_version,
            "run_id": self.runtime.run_id,
            "about": about,
        }

    async def capabilities(self, _arguments: dict, context: CallContext) -> dict:
        return await self.robot.capabilities(context)

    async def light_start(self, arguments: dict, context: CallContext) -> dict:
        await self.light_stop({}, CallContext.new())
        self.task_id = uuid.uuid4().hex
        self.operation = await self.robot.ear_light.set(
            self.task_id,
            context,
            red=arguments["red"],
            green=arguments["green"],
            blue=arguments["blue"],
            brightness=arguments.get("brightness", 255),
            mode=arguments.get("mode", "FIXEDCOLOR"),
            duration_ms=arguments.get("duration_ms", 10000),
        )
        return {"task_id": self.task_id, "operation_id": self.operation.operation_id, "state": "running"}

    async def light_status(self, _arguments: dict, _context: CallContext) -> dict:
        if self.operation is None:
            return {"state": "idle"}
        return await self.operation.status()

    async def light_stop(self, _arguments: dict, _context: CallContext) -> dict:
        if self.task_id is None:
            return {"state": "idle"}
        task_id = self.task_id
        result = await self.robot.cancel_task(task_id, CallContext.new())
        self.task_id = None
        self.operation = None
        return result

    async def shutdown(self) -> None:
        await self.light_stop({}, CallContext.new())

    def handlers(self) -> dict:
        return {
            "app_info": self.info,
            "app_capabilities": self.capabilities,
            "light_start": self.light_start,
            "light_status": self.light_status,
            "light_stop": self.light_stop,
        }


def main() -> None:
    runtime = Runtime.from_env()
    app = Application(runtime, Robot(runtime))
    serve(runtime, TOOLS, app.handlers(), on_shutdown=app.shutdown)


if __name__ == "__main__":
    main()
