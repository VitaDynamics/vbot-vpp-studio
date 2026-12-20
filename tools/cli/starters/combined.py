"""Serve the internal Agent tool and the LAN page on separate listeners."""
import asyncio

import uvicorn

from vbot_app_sdk import Runtime
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.mcp_server import application

from agent_tools import agent_tools
from status_page import build_app


def server(app, host, port):
    return uvicorn.Server(uvicorn.Config(app, host=host, port=port, access_log=False, log_level="warning"))


async def main():
    runtime = Runtime.from_env()
    svc = runtime.services["web"]
    servers = [
        server(application(runtime, *agent_tools(runtime)), runtime.mcp_host, runtime.mcp_port),
        server(build_app(runtime, Robot(runtime), "web"), svc.listen_host, svc.listen_port),
    ]
    tasks = [asyncio.create_task(listener.serve()) for listener in servers]
    while not all(listener.started for listener in servers):
        if any(task.done() for task in tasks):
            raise RuntimeError("Could not start application services")
        await asyncio.sleep(0.05)
    await runtime.ready()
    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    for listener in servers:
        listener.should_exit = True
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(main())
