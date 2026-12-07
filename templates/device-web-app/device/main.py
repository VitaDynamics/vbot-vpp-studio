"""Device-only LAN HTTP web application template."""
from __future__ import annotations

import asyncio
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from vbot_app_sdk import CallContext, Runtime
from vbot_app_sdk.broker import Robot


def build_app(runtime: Runtime, robot: Robot, service_name: str) -> Starlette:
    svc = runtime.services[service_name]

    async def index(_request: Request):
        return HTMLResponse(
            f"<!doctype html><html><body><h1>{runtime.app_id}</h1>"
            f"<p>run={svc.instance_id}</p>"
            f"<p><a href='./api/status'>View JSON Status</a></p></body></html>"
        )

    async def api_status(_request: Request):
        snap = await robot.status.snapshot(CallContext.new(), max_age_ms=2000, timeout_ms=2000)
        route_state = await runtime.service_state(service_name)
        return JSONResponse({
            "instance_id": svc.instance_id,
            "route_state": route_state.state,
            "battery_soc": snap.battery.sample.value.soc_percent if snap.battery.sample else None,
            "battery_error": snap.battery.error.code if snap.battery.error else None,
        })

    return Starlette(routes=[
        Route("/", index, methods=["GET"]),
        Route("/api/status", api_status, methods=["GET"]),
    ])


async def main() -> None:
    runtime = Runtime.from_env()
    robot = Robot(runtime)
    service_name = next(iter(runtime.services))
    svc = runtime.services[service_name]

    server = uvicorn.Server(uvicorn.Config(
        build_app(runtime, robot, service_name),
        host=svc.listen_host,
        port=svc.listen_port,
        access_log=False,
        log_level="warning",
    ))
    task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)

    await runtime.ready()
    await task


if __name__ == "__main__":
    asyncio.run(main())
