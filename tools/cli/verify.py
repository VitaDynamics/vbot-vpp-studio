"""Bounded smoke checks against a local Device process. Never open a browser."""
from __future__ import annotations

import asyncio
import json
from simulator.mock_runtime.reporting import write_report


async def _exercise(sim, args, evidence):
    from simulator.mock_runtime import run_scenario

    evidence.update(transport=sim.host.transport, ready_called=sim.host.audit.ready_called)
    if sim.host.manifest["components"].get("agent", {}).get("internal_mcp"):
        evidence["mcp_contract"] = {"status": "failed"}
        names = await sim.check_mcp_contract()
        evidence["mcp_contract"] = {"status": "passed", "tools": names}
    if args.scenario:
        evidence["scenario_steps"] = len(await run_scenario(sim.host, args.scenario))

    if sim.gateway:
        import httpx

        # Probe through the simulated public route, in addition to the host's backend probe.
        evidence["http"] = {}
        async with httpx.AsyncClient(trust_env=False, timeout=5) as client:
            for name, url in sim.gateway_urls().items():
                async with client.stream("GET", url) as response:
                    evidence["http"][name] = response.status_code
                    if not 200 <= response.status_code < 400:
                        raise RuntimeError(f"GET {name}/ returned HTTP {response.status_code}")

    if args.call:
        arguments = json.loads(args.arguments)
        if not isinstance(arguments, dict):
            raise ValueError("--arguments must be a JSON object")
        result = await sim.call_mcp_tool(args.call, arguments)
        evidence["tool_call"] = {"tool": args.call, "result": result}
        if not isinstance(result, dict) or result.get("isError") or "error" in result:
            raise RuntimeError(f"Tool {args.call} failed")

    await asyncio.sleep(args.duration)
    audit = sim.host.build_report(detailed=args.detailed_report)
    evidence["assertions_passed"] = audit["assertions_passed"]
    evidence.update(counts=audit["counts"], warning_count=audit["warning_count"])
    if args.report:
        write_report(args.report, audit)
        evidence["report"] = str(args.report)
        evidence["detail"] = audit["detail"]


async def verify_simulation(source, manifest, args, evidence):
    from simulator.mock_runtime import SimAppProcess

    device = manifest["components"].get("device")
    if not device:
        if args.call or args.scenario or args.report:
            raise ValueError("Simulation options require a Device component")
        evidence.update(status="skipped", reason="Agent-only app has no Device process")
        return
    if device.get("executables"):
        raise ValueError("Device executables require target hardware. Use build for package-only checks.")
    if not 0 < args.duration <= 300:
        raise ValueError("--duration must be positive and at most 300 seconds")
    if not args.call and args.arguments != "{}":
        raise ValueError("--arguments requires --call")
    async with SimAppProcess(source) as sim:
        try:
            await asyncio.wait_for(_exercise(sim, args, evidence), timeout=60 + args.duration)
        except asyncio.TimeoutError as exc:
            raise RuntimeError("Simulation timed out during scenario or service checks") from exc
        if sim.process.returncode is not None:
            raise RuntimeError(f"Device exited during simulation (code {sim.process.returncode})\n"
                               + "\n".join(sim.stderr_lines[-12:]))
    evidence["status"] = "passed"
