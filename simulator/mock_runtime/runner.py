"""Launch and test unmodified VPP apps locally against MockVppHost."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import signal
import sys
from typing import Any

from .gateway import SimHttpGateway
from .host import MockVppHost
from .scenario import run_scenario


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
    ) -> None:
        self.app_dir = Path(app_dir).resolve()
        self.usb_dir = Path(usb_dir).resolve() if usb_dir else None
        self.python_executable = python_executable or sys.executable
        self.host = MockVppHost(
            app_dir=self.app_dir,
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
        self._drain_tasks: list[asyncio.Task] = []

    async def start(self, *, ready_timeout: float = 15.0) -> "SimAppProcess":
        await self.host.start()
        if self.usb_dir is not None:
            self.host.device.mount_usb(self.usb_dir)
        cfg_path = self.host.write_sim_config()

        manifest = self.host.manifest
        device_cfg = manifest.get("components", {}).get("device")
        if not device_cfg:
            raise RuntimeError("This manifest has no device component (pure Agent Skill package).")
        entry = self.app_dir / device_cfg["entry"]

        repo_root = Path(__file__).resolve().parents[2]
        bootstrap_dir = Path(__file__).resolve().parent / "bootstrap"
        sdk_dir = repo_root / "sdk" / "python"
        env = os.environ.copy()
        py_parts = [str(bootstrap_dir), str(sdk_dir), str(entry.parent)]
        if env.get("PYTHONPATH"):
            py_parts.append(env["PYTHONPATH"])
        env["PYTHONPATH"] = os.pathsep.join(py_parts)
        env["VBOT_SIM_RUNTIME_CONFIG"] = str(cfg_path)
        env["VBOT_APP_RUNTIME_CONFIG"] = str(cfg_path)
        env["PYTHONUNBUFFERED"] = "1"

        self.process = await asyncio.create_subprocess_exec(
            self.python_executable,
            str(entry),
            cwd=str(self.app_dir),
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        self._drain_tasks = [
            asyncio.create_task(self._drain(self.process.stdout, self.stdout_lines)),
            asyncio.create_task(self._drain(self.process.stderr, self.stderr_lines)),
        ]
        await self._wait_ready(timeout=ready_timeout)

        # Start simulated :9080 reverse-proxy gateway for declared LAN HTTP services
        assert self.host.runtime is not None
        if self.host.runtime.services:
            self.gateway = await SimHttpGateway(port=self._gateway_port).start()
            for name, svc in self.host.runtime.services.items():
                route = self.gateway.register_route(
                    self.host.runtime.app_id,
                    name,
                    svc.listen_host,
                    svc.listen_port,
                    state="pending",
                )
                await self.gateway.probe_route(route.base_path)

        # Optional offline browser visual debugger
        if self._enable_ui:
            from simulator.web_preview import WebPreviewServer
            gw_urls = {
                name: self.gateway_url(name)
                for name in self.host.runtime.services
            } if self.gateway else {}
            self.ui_server = await WebPreviewServer(
                self.host, port=self._ui_port, gateway_urls=gw_urls
            ).start()
        return self

    async def _drain(self, stream: asyncio.StreamReader | None, bucket: list[str]) -> None:
        if stream is None:
            return
        while True:
            line = await stream.readline()
            if not line:
                return
            bucket.append(line.decode("utf-8", errors="replace").rstrip("\n"))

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

    def gateway_url(self, service_name: str | None = None) -> str:
        """Return the simulated :9080 reverse-proxy URL (/apps/<app_id>/<service>/)."""
        assert self.host.runtime is not None
        if self.gateway is None:
            raise RuntimeError("No public LAN HTTP gateway active for this app.")
        if service_name is None:
            service_name = next(iter(self.host.runtime.services))
        return self.gateway.route_url(self.host.runtime.app_id, service_name)

    async def call_mcp_tool(self, tool_name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """Call an internal MCP tool on the running app using its run credential."""
        import httpx

        assert self.host.runtime is not None
        if not self.host.runtime.mcp_port:
            raise RuntimeError("This app does not expose an internal MCP service.")
        url = f"http://{self.host.runtime.mcp_host}:{self.host.runtime.mcp_port}{self.host.runtime.mcp_path}"
        headers = {
            "Authorization": f"Bearer {self.host.runtime.credential}",
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            init_resp = await client.post(
                url,
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "vpp-simulator", "version": "1.0.0"},
                    },
                },
            )
            init_resp.raise_for_status()
            session_id = init_resp.headers.get("mcp-session-id")
            if session_id:
                headers["mcp-session-id"] = session_id
            await client.post(
                url,
                headers=headers,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
            )
            call_resp = await client.post(
                url,
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": tool_name, "arguments": arguments or {}},
                },
            )
            call_resp.raise_for_status()
            body = call_resp.json()
            return body.get("result", body)

    async def stop(self) -> None:
        if self.ui_server is not None:
            await self.ui_server.stop()
            self.ui_server = None
        if self.gateway is not None:
            await self.gateway.stop()
            self.gateway = None
        if self.process is not None and self.process.returncode is None:
            self.process.terminate()
            try:
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self.process.kill()
                await self.process.wait()
        for task in self._drain_tasks:
            task.cancel()
        if self._drain_tasks:
            await asyncio.gather(*self._drain_tasks, return_exceptions=True)
        await self.host.stop()

    async def __aenter__(self) -> "SimAppProcess":
        return await self.start()

    async def __aexit__(self, *_args) -> None:
        await self.stop()


async def _run_cli(args: argparse.Namespace) -> int:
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
        if args.scenario:
            summary["scenario_steps"] = len(await run_scenario(sim.host, args.scenario))

        if args.call:
            tool_name = args.call
            tool_args = json.loads(args.arguments) if args.arguments else {}
            summary["tool_call"] = {
                "tool": tool_name,
                "result": await sim.call_mcp_tool(tool_name, tool_args),
            }
            if args.report:
                Path(args.report).write_text(json.dumps(sim.host.build_report(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                summary["report"] = args.report
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return 0

        print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
        if args.duration > 0:
            await asyncio.sleep(args.duration)
        elif args.scenario and not args.ui:
            # Scenario finished and no interactive UI requested
            pass
        else:
            print("Simulator running. Press Ctrl+C to stop.", file=sys.stderr, flush=True)
            await stop_event.wait()

        if args.report:
            Path(args.report).write_text(json.dumps(sim.host.build_report(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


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
    parser.add_argument("--ui-port", type=int, default=0, help="Port for --ui visual debugger (default: auto)")
    parser.add_argument("--gateway-port", type=int, default=0, help="Port for simulated :9080 reverse-proxy gateway (default: auto)")
    parser.add_argument("--stream-hz", type=float, default=0.0, help="Periodic synthetic frame push rate for active continuous streams (0 = initial frame only)")
    parser.add_argument("--scenario", help="Optional JSON scenario timeline file to replay against the running app")
    parser.add_argument("--report", help="Optional output path to write structured JSON audit report on exit")
    return asyncio.run(_run_cli(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
