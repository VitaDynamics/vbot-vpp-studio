"""Expose a read-only Device tool to the Agent."""
import json
from pathlib import Path

from vbot_app_sdk import Runtime
from vbot_app_sdk.mcp_server import serve


def agent_tools(runtime):
    def app_info(_args, _context):
        return {"app_id": runtime.app_id, "app_version": runtime.app_version, "run_id": runtime.run_id}

    contract = Path(__file__).resolve().parents[1] / "contracts/mcp-tools.json"
    tools = json.loads(contract.read_text(encoding="utf-8"))["tools"]
    return tools, {"app_info": app_info}


if __name__ == "__main__":
    runtime = Runtime.from_env()
    serve(runtime, *agent_tools(runtime))
