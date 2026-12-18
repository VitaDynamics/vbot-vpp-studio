"""Skydive Embodied Cockpit — LAN HTTP VPP 1.0.0 Device Application."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route
from starlette.staticfiles import StaticFiles

from vbot_app_sdk import Runtime
from vbot_app_sdk.broker import Robot

from controller import CockpitController
from perception import PerceptionHub


def _web_root(runtime: Runtime) -> Path:
    candidate = runtime.resources / "web"
    if candidate.is_dir():
        return candidate
    return Path(__file__).resolve().parents[1] / "resources" / "web"


def build_app(
    runtime: Runtime,
    robot: Robot,
    service_name: str,
    perception: PerceptionHub,
    controller: CockpitController,
) -> Starlette:
    svc = runtime.services[service_name]
    web_dir = _web_root(runtime)

    def _check_instance(request: Request) -> JSONResponse | None:
        hdr = request.headers.get("X-VPP-Instance")
        if hdr and hdr != svc.instance_id:
            return JSONResponse(
                {"ok": False, "code": "STALE_INSTANCE", "message": "Refresh page to bind active app instance"},
                status_code=409,
            )
        return None

    async def _read_body(request: Request) -> dict[str, Any]:
        try:
            raw = await request.json()
            return raw if isinstance(raw, dict) else {}
        except Exception:
            return {}

    async def index(_request: Request) -> Response:
        html_path = web_dir / "index.html"
        html = html_path.read_text(encoding="utf-8")
        html = html.replace("__INSTANCE_ID__", svc.instance_id).replace("__APP_ID__", runtime.app_id)
        return HTMLResponse(html)

    async def api_status(_request: Request) -> JSONResponse:
        route_state = await runtime.service_state(service_name)
        return JSONResponse({
            "app_id": runtime.app_id,
            "instance_id": svc.instance_id,
            "route_state": route_state.state,
            "perception": perception.snapshot_dict(),
            "controller": controller.status_dict(),
        })

    async def api_video_mp4(_request: Request) -> StreamingResponse:
        return StreamingResponse(
            perception.iter_fmp4_stream(),
            media_type="video/mp4",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
                "X-Video-Codec": perception.video_codec,
            },
        )

    async def api_camera_jpg(_request: Request) -> Response:
        res = await perception.capture_snapshot(force=False)
        if not perception.last_jpeg:
            return JSONResponse(res, status_code=503)
        return Response(
            content=perception.last_jpeg,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store", "X-Frame-Seq": str(perception.jpeg_seq)},
        )

    async def api_snapshot(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        res = await perception.capture_snapshot(force=True)
        return JSONResponse(res, status_code=200 if res.get("ok") else 429)

    async def api_events(request: Request) -> StreamingResponse:
        async def gen():
            while True:
                if await request.is_disconnected():
                    break
                payload = {
                    "instance_id": svc.instance_id,
                    "perception": perception.snapshot_dict(),
                    "controller": controller.status_dict(),
                }
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
                await asyncio.sleep(0.25)

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    async def api_move(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        body = await _read_body(request)
        res = await controller.execute_move(
            preset=body.get("preset"),
            vx=body.get("vx"),
            vy=body.get("vy"),
            wz=body.get("wz"),
            duration_ms=body.get("duration_ms"),
        )
        return JSONResponse(res, status_code=200 if res.get("ok") else 409)

    async def api_stop(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        res = await controller.emergency_stop()
        return JSONResponse(res)

    async def api_posture(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        body = await _read_body(request)
        res = await controller.execute_posture(str(body.get("posture", "")))
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    async def api_head(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        body = await _read_body(request)
        res = await controller.execute_head(str(body.get("direction", "")))
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    async def api_action(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        body = await _read_body(request)
        res = await controller.execute_action(
            str(body.get("name", "")),
            components=str(body.get("components", "all")),
        )
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    async def api_speak(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        body = await _read_body(request)
        res = await controller.execute_speak(str(body.get("text", "")))
        return JSONResponse(res, status_code=200 if res.get("ok") else 400)

    async def api_safety(request: Request) -> JSONResponse:
        if err := _check_instance(request):
            return err
        body = await _read_body(request)
        if "auto_brake" in body:
            controller.auto_brake = bool(body["auto_brake"])
        if "brake_threshold_m" in body:
            val = float(body["brake_threshold_m"])
            controller.brake_threshold_m = max(0.25, min(1.5, val))
        return JSONResponse({
            "ok": True,
            "auto_brake": controller.auto_brake,
            "brake_threshold_m": controller.brake_threshold_m,
        })

    app = Starlette(routes=[
        Route("/", index, methods=["GET"]),
        Route("/api/status", api_status, methods=["GET"]),
        Route("/api/events", api_events, methods=["GET"]),
        Route("/api/video.mp4", api_video_mp4, methods=["GET"]),
        Route("/api/camera.jpg", api_camera_jpg, methods=["GET"]),
        Route("/api/snapshot", api_snapshot, methods=["POST"]),
        Route("/api/move", api_move, methods=["POST"]),
        Route("/api/stop", api_stop, methods=["POST"]),
        Route("/api/posture", api_posture, methods=["POST"]),
        Route("/api/head", api_head, methods=["POST"]),
        Route("/api/action", api_action, methods=["POST"]),
        Route("/api/speak", api_speak, methods=["POST"]),
        Route("/api/safety", api_safety, methods=["POST"]),
    ])
    app.mount("/assets", StaticFiles(directory=str(web_dir)), name="assets")
    return app


async def main() -> None:
    runtime = Runtime.from_env()
    robot = Robot(runtime)
    service_name = "web" if "web" in runtime.services else next(iter(runtime.services))
    svc = runtime.services[service_name]

    perception = PerceptionHub(runtime, robot)
    controller = CockpitController(robot, perception)

    app = build_app(runtime, robot, service_name, perception, controller)
    server = uvicorn.Server(uvicorn.Config(
        app,
        host=svc.listen_host,
        port=svc.listen_port,
        access_log=False,
        log_level="warning",
    ))
    serve_task = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.05)

    await controller.initialize()
    perception.start()
    await runtime.ready()
    try:
        await serve_task
    finally:
        await controller.emergency_stop()
        await perception.stop()


if __name__ == "__main__":
    asyncio.run(main())
