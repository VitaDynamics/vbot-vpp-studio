"""Show the robot battery level on a LAN page and refresh it through the gateway."""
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
        data = await robot.status.snapshot(CallContext.new(), max_age_ms=2000, timeout_ms=2000)
        value = data.battery.sample.value.soc_percent if data.battery.sample else None
        reading = f"{value:.0f}%" if value is not None else "暂无数据"
        return HTMLResponse(
            '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>机器人电量</title><style>body{display:grid;justify-content:center;'
            'align-content:center;min-height:90vh;font:20px system-ui;background:#f2f3ef;color:#15261b}'
            'output{font:600 18vw system-ui;letter-spacing:-.05em}small{font:14px system-ui;color:#586456}'
            '</style></head><body><h1>机器人电量</h1>'
            f'<output>{reading}</output><small>每 3 秒刷新</small>'
            '<script>const out=document.querySelector("output");setInterval(async()=>{'
            'try{const r=await fetch("./api/status",{cache:"no-store"});'
            'const v=(await r.json()).battery_soc;out.value=Number.isFinite(v)?Math.round(v)+"%":"暂无数据"}'
            'catch{out.value="连接中断"}},3000)</script></body></html>',
            headers={"Cache-Control": "no-store"},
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
