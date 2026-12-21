"""Allowlisted, shareable evidence for a completed verification."""
from pathlib import Path


def delivery_summary(result, manifest):
    components = sorted(manifest["components"])
    sim = result["simulation"]
    contract = sim.get("mcp_contract")
    call = sim.get("tool_call")
    called = [call["tool"]] if call else []
    tools = contract["tools"] if contract else []
    verified = ["static_checks", "package_validation"]
    gaps = ["robot_installation"]
    if "agent" in components:
        gaps.append("agent_skill_execution")
    if "device" in components:
        verified.append("device_simulation")
        gaps.append("physical_effects")
        (verified if sim.get("assertions_passed") else gaps).append("scenario_assertions")
    if sim.get("http"):
        verified.append("gateway_get")
        gaps.append("browser_rendering")
    if contract:
        verified.append("mcp_contract")
    if called:
        verified.append("mcp_call")
    (verified if result["tests"] == "passed" else gaps).append("app_tests")

    return {
        "studio_delivery_version": 1,
        "ok": True,
        "app_id": result["app_id"],
        "version": result["version"],
        "components": components,
        "verified": verified,
        "not_verified": gaps,
        "simulation": sim["status"],
        "http": sim.get("http", {}),
        "mcp_contract": contract["status"] if contract else "not_applicable",
        "tools_called": called,
        "tools_not_called": sorted(set(tools) - set(called)),
        "scenario_steps": sim.get("scenario_steps", 0),
        "assertions_passed": sim.get("assertions_passed", 0),
        "tests": result["tests"],
        "test_counts": result.get("test_counts"),
        "warning_count": len(result["warnings"]) + sim.get("warning_count", 0),
        "required_capabilities": result["required_capabilities"],
        "optional_capabilities": result["optional_capabilities"],
        "artifact": {
            "filename": Path(result["output"]).name,
            "bytes": result["bytes"],
            "sha256": result["sha256"],
            "payload_digest": result["payload_digest"],
        },
    }
