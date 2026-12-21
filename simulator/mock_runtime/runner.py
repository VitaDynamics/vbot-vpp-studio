"""Launch and test unmodified VPP apps locally against MockVppHost."""
from __future__ import annotations

import argparse
import asyncio
from collections import deque
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import webbrowser
from typing import Any

from .gateway import SimHttpGateway
from .host import MockVppHost
from .scenario import run_scenario
from .workspace import copy_project
from .reporting import report_path, write_report


class SimAppProcess:
    """Runs an unmodified VPP application directory as a local subprocess."""

    def __init__(
        self,
        app_dir: str | Path,
        *,
        usb_dir: str | Path | None = None,
        enforce_capabilities: bool = True,
        network_effective: bool = True,
        python_executable: str | None = None,
        gateway_port: int = 0,
        stream_tick_hz: float = 0.0,
        enable_ui: bool = False,
        ui_port: int = 0,
        transport: str | None = None,
    ) -> None:
        self.app_dir = Path(app_dir).resolve()
        self._workspace: tempfile.TemporaryDirectory | None = None
        self.usb_dir = Path(usb_dir).resolve() if usb_dir else None
        self.python_executable = python_executable or sys.executable
        self.host = MockVppHost(
            app_dir=self.app_dir,
            transport=transport,
            enforce_capabilities=enforce_capabilities,
            network_effective=network_effective,
            stream_tick_hz=stream_tick_hz,
        )
        self.gateway: SimHttpGateway | None = None
        self._gateway_port = int(gateway_port)
        self._enable_ui = bool(enable_ui)
        self._ui_port = int(ui_port)
        self.ui_server: Any = None
        self.process: asyncio.subprocess.Process | None = None
        self.stdout_lines: list[str] = []
        self.stderr_lines: list[str] = []
        # Keep interleaved process output separate from the exported simulator audit.
        self.console: deque[str] = deque(maxlen=120)
        self._drain_tasks: list[asyncio.Task] = []

    async def start(self, *, ready_timeout: float = 15.0) -> "SimAppProcess":
        try:
            return await self._start(ready_timeout)
        except BaseException:
            await self.stop()
            raise

    async def _start(self, ready_timeout: float) -> "SimAppProcess":
        self._workspace = tempfile.TemporaryDirectory(prefix="vpp-run-")
        work = Path(self._workspace.name) / self.app_dir.name
        copy_project(self.app_dir, work)
        self.host.app_dir = work
        await self.host.start()
        if self.usb_dir is not None:
            self.host.device.mount_usb(self.usb_dir)
        cfg_path = self.host.write_sim_config()

        manifest = self.host.manifest
        device_cfg = manifest.get("components", {}).get("device")
        if not device_cfg:
            raise RuntimeError("This manifest has no device component (pure Agent Skill package).")
        entry = work / device_cfg["entry"]

        launch = Path(__file__).resolve().parent / "bootstrap" / "launch.py"
        env = os.environ.copy()
        env["VBOT_SIM_RUNTIME_CONFIG"] = str(cfg_path)
        env["VBOT_APP_RUNTIME_CONFIG"] = str(cfg_path)
        env["PYTHONUNBUFFERED"] = "1"

        # Bind each route before launch. runtime.ready() alone does not make it routable.
        assert self.host.runtime is not None
        if self.host.runtime.services:
            self.gateway = await SimHttpGateway(port=self._gateway_port).start()
            for name, svc in self.host.runtime.services.items():
                self.host.http_routes[name] = self.gateway.register_route(
                    self.host.runtime.app_id, name, svc.listen_host, svc.listen_port,
                )

        self.process = await asyncio.create_subprocess_exec(
            self.python_executable,
            "-X", "utf8", "-u", str(launch), str(entry),
            cwd=str(work),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._drain_tasks = [
            asyncio.create_task(self._observe_exit()),
            asyncio.create_task(self._drain(self.process.stdout, self.stdout_lines)),
            asyncio.create_task(self._drain(self.process.stderr, self.stderr_lines)),
        ]
        await self._wait_ready(timeout=ready_timeout)

        self.host.audit.record_event("runtime", f"{self.host.app_id} · {self.host.app_version}")
        self.console.append(f"studio  {device_cfg['entry']} · started")
        if self.gateway:
            for route in self.host.http_routes.values():
                if not await self.gateway.probe_route(route.base_path):
                    raise RuntimeError(f"SERVICE_NOT_READY: GET / probe failed for {route.service_name}")
                self.host.audit.record_event("http", f"{route.base_path}/  →  {route.service_state}")
                self.console.append(f"studio  {route.base_path}/ · {route.service_state}")

        # Optional offline browser visual debugger
        if self._enable_ui:
            from simulator.web_preview import WebPreviewServer
            self.ui_server = await WebPreviewServer(
                self.host, port=self._ui_port, gateway_urls=self.gateway_urls()
            ).start()
        return self

    async def _observe_exit(self) -> None:
        assert self.process is not None
        code = await self.process.wait()
        for route in self.host.http_routes.values():
            route.state = "stopped"
        self.host.audit.record_event("runtime", f"Process exited ({code})", exit_code=code)

    async def _drain(self, stream: asyncio.StreamReader | None, bucket: list[str]) -> None:
        if stream is None:
            return
        while True:
            try:
                line = await stream.readline()
            except ValueError:  # StreamReader discarded an overlong line. Keep draining the child.
                self.console.append("… Long line truncated")
                continue
            if not line:
                return
            text = line.decode("utf-8", errors="replace").rstrip("\r\n")
            bucket.append(text)
            prefix = "stderr" if bucket is self.stderr_lines else "stdout"
            self.console.append(f"{prefix}  " + (text if len(text) <= 1024 else text[:1024] + "…"))
            if len(bucket) > 2000:
                del bucket[:1000]

    async def _wait_ready(self, *, timeout: float) -> None:
        assert self.host.runtime is not None and self.process is not None
        needs_ready_call = (not self.host.runtime.mcp_port) or bool(self.host.runtime.services)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout

        while loop.time() < deadline:
            if self.process.returncode is not None:
                err = "\n".join(self.stderr_lines[-20:])
                raise RuntimeError(f"App exited early with code {self.process.returncode}:\n{err}")

            ready_ok = (not needs_ready_call) or self.host.audit.ready_called
            mcp_ok = True
            if self.host.runtime.mcp_port:
                mcp_ok = await self._tcp_open(self.host.runtime.mcp_host, self.host.runtime.mcp_port)
            http_ok = True
            for svc in self.host.runtime.services.values():
                if not await self._tcp_open(svc.listen_host, svc.listen_port):
                    http_ok = False
                    break
            if ready_ok and mcp_ok and http_ok:
                return
            await asyncio.sleep(0.05)

        raise TimeoutError(
            f"App did not become ready within {timeout}s. stderr:\n" + "\n".join(self.stderr_lines[-20:])
        )

    async def _tcp_open(self, host: str, port: int) -> bool:
        try:
            _, writer = await asyncio.wait_for(asyncio.open_connection(host, port), timeout=0.2)
            writer.close()
            await writer.wait_closed()
            return True
        except OSError:
            return False

    def http_url(self, service_name: str | None = None) -> str:
        assert self.host.runtime is not None
        if service_name is None:
            service_name = next(iter(self.host.runtime.services))
        svc = self.host.runtime.services[service_name]
        return f"http://{svc.listen_host}:{svc.listen_port}"

    def gateway_urls(self) -> dict[str, str]:
        if not self.gateway:
            return {}
        return {name: self.gateway_url(name) for name in self.host.runtime.services}

    def gateway_url(self, service_name: str | None = None) -> str:
        """Return the simulated :9080 reverse-proxy URL (/apps/<app_id>/<service>/)."""
        assert self.host.runtime is not None
        if self.gateway is None:
            raise RuntimeError("No public LAN HTTP gateway active for this app.")
        if service_name is None:
            service_name = next(iter(self.host.runtime.services))
        return self.gateway.route_url(self.host.runtime.app_id, service_name)

    async def check_mcp_contract(self) -> list[str]:
        """Compare the original contract to the live inventory without invoking a tool."""
        from .mcp_client import compare_tools, list_tools, session

        mcp = self.host.manifest["components"]["agent"]["internal_mcp"]
        declared = json.loads((self.app_dir / mcp["contract"]).read_text(encoding="utf-8"))
        async with session(self.host.runtime) as request:
            return compare_tools(declared["tools"], await list_tools(request))

    async def call_mcp_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        from .mcp_client import session

        async with session(self.host.runtime) as request:
            return await request("tools/call", {"name": tool_name, "arguments": arguments or {}})

    async def stop(self) -> None:
        if self.ui_server is not None:
            await self.ui_server.stop()
            self.ui_server = None
        if self.gateway is not None:
            await self.gateway.stop()
            self.gateway = None
        if self.process is not None and self.process.returncode is None:
            try:
                self.process.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
        for task in self._drain_tasks:
            task.cancel()
        if self._drain_tasks:
            await asyncio.gather(*self._drain_tasks, return_exceptions=True)
        try:
            await self.host.stop()
        finally:
            self.host.app_dir = self.app_dir
            if self._workspace is not None:
                self._workspace.cleanup()
                self._workspace = None

    async def __aenter__(self) -> "SimAppProcess":
        return await self.start()

    async def __aexit__(self, *_args) -> None:
        await self.stop()


async def run_cli(args: argparse.Namespace) -> dict | None:
    args.report = report_path(args.report, args.app_dir, args.scenario)
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    async with SimAppProcess(
        args.app_dir,
        usb_dir=args.usb_dir,
        enforce_capabilities=not args.no_enforce_caps,
        network_effective=not args.offline,
        gateway_port=args.gateway_port,
        stream_tick_hz=args.stream_hz,
        enable_ui=args.ui,
        ui_port=args.ui_port,
    ) as sim:
        rt = sim.host.runtime
        assert rt is not None
        summary: dict[str, Any] = {
            "ok": True,
            "app_id": rt.app_id,
            "run_id": rt.run_id,
            "ready_called": sim.host.audit.ready_called,
            "http_services": {
                name: {
                    "gateway_url": sim.gateway_url(name),
                    "direct_url": f"http://{svc.listen_host}:{svc.listen_port}/",
                    "base_path": svc.base_path,
                }
                for name, svc in rt.services.items()
            },
            "visual_debugger_url": sim.ui_server.url if sim.ui_server else None,
            "mcp_endpoint": f"http://{rt.mcp_host}:{rt.mcp_port}{rt.mcp_path}" if rt.mcp_port else None,
        }
        if args.open_browser and sim.ui_server:
            webbrowser.open(sim.ui_server.url)
        if args.scenario:
            summary["scenario_steps"] = len(await run_scenario(sim.host, args.scenario))

        if not args.call and args.arguments != "{}":
            raise ValueError("--arguments requires --call")
        if args.call:
            tool_name = args.call
            tool_args = json.loads(args.arguments) if args.arguments else {}
            if not isinstance(tool_args, dict):
                raise ValueError("--arguments must be a JSON object")
            result = await sim.call_mcp_tool(tool_name, tool_args)
            summary["tool_call"] = {"tool": tool_name, "result": result}
            if result.get("isError") or "error" in result:
                raise RuntimeError(f"Tool {tool_name} failed")
        elif args.duration > 0:
            if args.ui:
                print(summary["visual_debugger_url"], file=sys.stderr, flush=True)
            await asyncio.sleep(args.duration)
            if sim.process.returncode is not None:
                raise RuntimeError(f"Device exited during simulation (code {sim.process.returncode})")
        elif args.ui or not args.scenario:
            print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
            print("Simulator running. Press Ctrl+C to stop.", file=sys.stderr, flush=True)
            await stop_event.wait()
            summary = None  # Interactive sessions already printed their startup output.

        if args.report:
            write_report(args.report, sim.host.build_report(detailed=args.detailed_report))
            if summary is not None:
                summary["report"] = str(args.report)
        return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run a VPP app locally inside the MockVppHost simulator.")
    parser.add_argument("app_dir", help="Path to VPP app directory containing manifest.json")
    parser.add_argument("--usb-dir", help="Optional local folder mounted as a virtual read-only USB drive")
    parser.add_argument("--call", help="Optional MCP tool name to invoke once and exit")
    parser.add_argument("--arguments", default="{}", help="JSON arguments for --call")
    parser.add_argument("--duration", type=float, default=0.0, help="Run for N seconds then exit (0 = until Ctrl+C)")
    parser.add_argument("--offline", action="store_true", help="Simulate network.internet.v1 effective=false")
    parser.add_argument("--no-enforce-caps", action="store_true", help="Disable strict capability enforcement")
    parser.add_argument("--ui", action="store_true", help="Launch offline browser visual debugger (simulator/web_preview)")
    parser.add_argument("--open-browser", action="store_true")
    parser.add_argument("--ui-port", type=int, default=0, help="Port for --ui visual debugger (default: auto)")
    parser.add_argument("--gateway-port", type=int, default=0, help="Port for simulated :9080 reverse-proxy gateway (default: auto)")
    parser.add_argument("--stream-hz", type=float, default=0.0, help="Periodic synthetic frame push rate for active continuous streams (0 = initial frame only)")
    parser.add_argument("--scenario", help="Optional JSON scenario timeline file to replay against the running app")
    parser.add_argument("--report", help="Optional output path to write structured JSON audit report on exit")
    parser.add_argument("--detailed-report", action="store_true", help="Include raw event content in --report")
    summary = asyncio.run(run_cli(parser.parse_args()))
    if summary is not None:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
