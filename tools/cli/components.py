"""Assemble a VPP project from independent Agent and Device components."""
from __future__ import annotations

import json
from pathlib import Path
import shutil

STARTERS = Path(__file__).parent / "starters"
TEMPLATES = Path(__file__).resolve().parents[2] / "templates"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def create_project(target, app_id, components, *, lan_page=False, agent_tool=False):
    if (not isinstance(components, list) or not components or
            any(c not in ("agent", "device") for c in components) or len(set(components)) != len(components)):
        raise ValueError("请选择 Agent、Device 或两者")
    device = "device" in components
    agent = "agent" in components
    if lan_page and not device:
        raise ValueError("局域网状态页需要 Device")
    if agent_tool and not (agent and device):
        raise ValueError("设备工具需要同时选择 Agent 和 Device")

    # Start from the same runtime profiles as the existing CLI examples.
    base = TEMPLATES / ("device-web-app" if device else "skill-only-app")
    manifest = json.loads((base / "manifest.json").read_text(encoding="utf-8"))
    manifest["app_id"] = app_id
    manifest["display"] = {"name": app_id, "description": " + ".join(c.title() for c in sorted(components))}
    target.mkdir(parents=True)
    if device:
        folder = target / "device"
        folder.mkdir()
        manifest["compatibility"]["optional_capabilities"] = []
        if not lan_page:
            del manifest["services"]
            manifest["compatibility"]["required_capabilities"] = []
        else:
            shutil.copyfile(base / "device/main.py", folder / ("status_page.py" if agent_tool else "main.py"))
        if agent_tool:
            shutil.copyfile(STARTERS / "linked.py", folder / ("agent_tools.py" if lan_page else "main.py"))
        if agent_tool and lan_page:
            shutil.copyfile(STARTERS / "combined.py", folder / "main.py")
        elif not agent_tool and not lan_page:
            shutil.copyfile(STARTERS / "device.py", folder / "main.py")
        (folder / "requirements.lock").write_text("mcp==1.30.0\n" if agent_tool else "", encoding="utf-8", newline="\n")
    if agent:
        skill = app_id.replace("_", "-")
        folder = target / "agent" / "skills" / skill
        folder.mkdir(parents=True)
        config = manifest["components"]["agent"] = {"skills": [f"agent/skills/{skill}"]}
        prompt = "简要介绍本应用的用途，并说明如何开始使用。"
        if agent_tool:
            config["internal_mcp"] = {"service": "tools", "path": "/mcp", "contract": "contracts/mcp-tools.json"}
            manifest.setdefault("services", {})["tools"] = {
                "protocol": "streamable-http", "allowed_callers": ["platform.harness"]}
            contract = TEMPLATES / "agent-mcp-app/contracts/mcp-tools.json"
            tools = json.loads(contract.read_text(encoding="utf-8"))["tools"]
            write_json(target / "contracts/mcp-tools.json", {"tools": [next(t for t in tools if t["name"] == "app_info")]})
            prompt = "调用 `app_info` 查询应用 ID 和版本，按实际结果回答。查询失败时说明原因。"
        (folder / "SKILL.md").write_text(
            f"---\nname: {skill}\ndescription: 当用户询问 {app_id} 应用信息时使用。\n---\n\n{prompt}\n",
            encoding="utf-8", newline="\n")
    write_json(target / "manifest.json", manifest)
