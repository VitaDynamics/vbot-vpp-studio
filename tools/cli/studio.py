"""Local workspace UI. Only explicit user actions may start a project or its tests."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import webbrowser

from starlette.applications import Starlette
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from starlette.routing import Route
import uvicorn

from simulator.mock_runtime import SimAppProcess


class Workspace:
    def __init__(self, root: Path, address: str):
        self.root = root.resolve()
        self.address = address
        self.token = secrets.token_urlsafe(32)
        self.running: dict[str, SimAppProcess] = {}
        self.last_logs = {}
        self.builds = {}
        self.lock = asyncio.Lock()

    def project(self, name):
        if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,47}", name):
            raise ValueError("Enter a valid app ID.")
        path = self.root / "apps" / name
        if path.resolve() != path:
            raise ValueError("Linked project folders are not supported.")
        return path

    def projects(self):
        result = []
        for manifest in sorted((self.root / "apps").glob("*/manifest.json")):
            name = manifest.parent.name
            try:
                self.project(name)
                data = json.loads(manifest.read_text(encoding="utf-8"))
                components = data["components"]
                selected = [key for key in ("agent", "device") if key in components]
                if not isinstance(components, dict) or not selected or any(
                        not isinstance(components[c], dict) for c in selected):
                    raise ValueError("Missing app components.")
                item = dict(id=name, title=data.get("display", {}).get("name", name),
                            version=data["version"], components=selected,
                            can_simulate="device" in selected and not components["device"].get("executables"))
            except (ValueError, OSError, TypeError, KeyError, AttributeError):
                item = dict(id=name, title="Check the app folder and manifest.json.", version="?", components=[], can_simulate=False)
            item["has_tests"] = (manifest.parent / "tests").is_dir()
            if name in self.builds:
                item["build"] = self.builds[name]
            if name in self.last_logs:
                item["last_status"] = self.last_logs[name]["status"]
            sim = self.running.get(name)
            if sim and sim.process.returncode is None:
                item["debug"] = sim.ui_server.url
                if sim.gateway:
                    item["web"] = sim.gateway_url()
            result.append(item)
        return result

    async def cli(self, *args):
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-X", "utf8", str(self.root / "tools/cli/vpp_dev.py"), *args,
            cwd=self.root, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=180)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
        raw = stdout.decode("utf-8", "replace")
        log = stderr.decode("utf-8", "replace")
        if proc.returncode:
            raise ValueError((raw + log)[-5000:])
        if args[0] == "test-app":
            # unittest writes its human-readable progress and summary to stderr.
            return {"ok": True, "report": log[-16000:]}
        return json.loads(raw)

    def remember_logs(self, name, sim, status):
        if name not in self.last_logs and len(self.last_logs) >= 30:
            del self.last_logs[next(iter(self.last_logs))]
        self.last_logs[name] = {"status": status, "lines": list(sim.console), "run_id": sim.host.run_id}

    async def reap(self, name):
        sim = self.running.get(name)
        if sim and sim.process.returncode is not None:
            self.running.pop(name)
            await sim.stop()
            self.remember_logs(name, sim, f"exited · {sim.process.returncode}")

    async def launch(self, path, restart):
        name = path.name
        previous = self.running.get(name)
        if restart and not previous:
            raise ValueError("The simulation has stopped. Start it again.")
        if previous and not restart:
            raise ValueError("The simulation is running. Refresh the list.")
        # Keep the current process if the edited project fails preflight.
        await self.cli("check", str(path))
        sim = SimAppProcess(path, enable_ui=not previous)
        preview = None
        try:
            if previous:
                self.running.pop(name)
                preview, previous.ui_server = previous.ui_server, None
                await previous.stop()
            await sim.start()
            if preview:
                preview.switch_run(sim.host, sim.gateway_urls())
                sim.ui_server = preview
        except BaseException:
            if preview:
                await preview.stop()
            self.remember_logs(name, sim, "failed")
            raise
        self.running[name] = sim
        self.last_logs.pop(name, None)
        return {"debug": sim.ui_server.url, "web": sim.gateway_url() if sim.gateway else None}

    def artifact(self, name):
        info = self.builds.get(name)
        if not info:
            raise ValueError("Build and validate the app first.")
        path = Path(info["output"])
        if (path.parent != self.root / "dist" or path.suffix != ".vbot" or
                path.resolve() != path or not path.is_file()):
            self.builds.pop(name)
            raise ValueError("The package was moved or deleted. Build it again.")
        return path

    async def action(self, body):
        action, name = body["action"], body.get("id")
        if action == "list":
            for key in list(self.running):
                await self.reap(key)
            return self.projects()
        if action == "doctor":
            return await self.cli("doctor")
        if action in ("apps", "dist"):
            path = self.root / action
            path.mkdir(exist_ok=True)
        else:
            path = self.project(name)
            if action == "create":
                components = body.get("components")
                if not isinstance(components, list) or not components or any(
                        key not in ("agent", "device") for key in components):
                    raise ValueError("Select the app components.")
                flags = [flag for key, flag in (("lan_page", "--lan-page"), ("agent_tool", "--agent-tool"))
                         if body.get(key) is True]
                return await self.cli("new-app", name, "--components", *components, *flags)
            await self.reap(name)
            if action == "logs":
                sim = self.running.get(name)
                if sim:
                    return {"status": "running", "lines": list(sim.console), "run_id": sim.host.run_id}
                return self.last_logs.get(name, {"status": "idle", "lines": []})
            if action == "stop":
                sim = self.running.pop(name, None)
                if sim:
                    await sim.stop()
                    self.remember_logs(name, sim, "stopped")
                return {"stopped": name}
            if action == "reveal":
                package = self.artifact(name)
                if sys.platform == "win32":
                    subprocess.Popen(["explorer.exe", "/select,", str(package)])
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", "-R", str(package)])
                else:
                    subprocess.Popen(["xdg-open", str(package.parent)])
                return {"output": str(package)}
            if not (path / "manifest.json").is_file():
                raise ValueError("The app is missing manifest.json.")
            if action == "test":
                return await self.cli("test-app", str(path))
            if action == "check":
                return await self.cli("check", str(path), "--files")
            if action == "build":
                result = await self.cli("build", str(path))
                self.builds[name] = {key: result[key] for key in ("output", "bytes", "sha256")}
                self.artifact(name)
                return result
            if action in ("start", "restart"):
                return await self.launch(path, action == "restart")
            if action != "folder":
                raise ValueError("Unknown action.")
        if sys.platform == "win32":
            os.startfile(path)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)])
        return {"folder": str(path)}

    async def handle(self, request):
        if request.headers.get("host") != self.address:
            return PlainTextResponse("Invalid host", 403)
        if request.method == "GET":
            if request.url.path == "/i18n.js":
                return FileResponse(self.root / "simulator/web_preview/i18n.js", media_type="text/javascript",
                                    headers={"Cache-Control": "no-store"})
            if request.url.path == "/guide":
                guide = "windows.zh-CN.md" if request.query_params.get("lang") == "zh-CN" else "windows.md"
                return PlainTextResponse((self.root / "docs" / guide).read_text(encoding="utf-8"))
            html = Path(__file__).with_name("studio.html").read_text(encoding="utf-8")
            return HTMLResponse(html.replace("__SESSION__", self.token), headers={
                "Cache-Control": "no-store", "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; script-src 'nonce-" + self.token +
                                           "'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
            })
        if (request.headers.get("origin") != "http://" + self.address
                or not secrets.compare_digest(request.headers.get("x-vpp-session", ""), self.token)):
            return PlainTextResponse("Invalid session", 403)
        try:
            body = await request.json()
            async with self.lock:
                result = await self.action(body)
            return JSONResponse(result)
        except Exception as exc:
            return JSONResponse({"error": str(exc) or type(exc).__name__}, status_code=400)

    def app(self):
        return Starlette(routes=[Route("/", self.handle), Route("/guide", self.handle),
                                 Route("/i18n.js", self.handle),
                                 Route("/api", self.handle, methods=["POST"])])

    async def close(self):
        await asyncio.gather(*(sim.stop() for sim in self.running.values()))
        self.running.clear()


async def serve(root, open_browser):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        workspace = Workspace(root, f"127.0.0.1:{sock.getsockname()[1]}")
        url = "http://" + workspace.address + "/"
        server = uvicorn.Server(uvicorn.Config(workspace.app(), log_level="warning", access_log=False))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started and not task.done():
                await asyncio.sleep(0.05)
            if server.started:
                print(f"VPP Studio   {url}   Ctrl+C to exit", flush=True)
                if open_browser:
                    webbrowser.open(url)
            await task
        finally:
            await workspace.close()
