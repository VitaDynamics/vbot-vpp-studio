"""JSON Streamable HTTP client for the local VPP MCP server."""
from __future__ import annotations

from contextlib import asynccontextmanager
from itertools import count
import json
import re


class ContractMismatch(ValueError):
    """The running tool inventory differs from the public app contract."""


@asynccontextmanager
async def session(runtime):
    import httpx

    if not runtime.mcp_port:
        raise RuntimeError("This app does not expose an internal MCP service.")
    url = f"http://{runtime.mcp_host}:{runtime.mcp_port}{runtime.mcp_path}"
    headers = {
        "Authorization": f"Bearer {runtime.credential}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    # Retry connection establishment only. Never replay a tool invocation.
    transport = httpx.AsyncHTTPTransport(retries=3, trust_env=False)
    async with httpx.AsyncClient(timeout=10, transport=transport, trust_env=False) as client:
        ids = count(1)

        async def request(method, params):
            number = next(ids)
            response = await client.post(url, headers=headers, json={
                "jsonrpc": "2.0", "id": number, "method": method, "params": params,
            })
            response.raise_for_status()
            body = response.json()
            if (not isinstance(body, dict) or body.get("id") != number or body.get("jsonrpc") != "2.0"
                    or "error" in body or not isinstance(body.get("result"), dict)):
                raise RuntimeError(f"Invalid MCP response to {method}")
            if method == "initialize" and (sid := response.headers.get("mcp-session-id")):
                headers["mcp-session-id"] = sid
            return body["result"]

        await request("initialize", {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "vpp-simulator", "version": "1.0.0"},
        })
        try:
            response = await client.post(url, headers=headers, json={
                "jsonrpc": "2.0", "method": "notifications/initialized",
            })
            response.raise_for_status()
            yield request
        finally:
            if "mcp-session-id" in headers:
                # Cleanup must not mask the outcome of a completed call.
                try:
                    await client.delete(url, headers=headers, timeout=1)
                except httpx.HTTPError:
                    pass


async def list_tools(request):
    tools, cursors = [], set()
    params = {}
    while True:
        page = await request("tools/list", params)
        if not isinstance(page.get("tools"), list):
            raise ContractMismatch("Invalid MCP tools/list result")
        tools.extend(page["tools"])
        if len(tools) > 64:
            raise ContractMismatch("MCP tools/list exceeds the VPP limit of 64 tools")
        cursor = page.get("nextCursor")
        if cursor is None:
            return tools
        if not isinstance(cursor, str) or not cursor or cursor in cursors or len(cursors) >= 64:
            raise ContractMismatch("Invalid pagination in MCP tools/list")
        cursors.add(cursor)
        params = {"cursor": cursor}


def compare_tools(declared, advertised):
    def index(entries):
        result = {}
        for entry in entries:
            name = entry.get("name") if isinstance(entry, dict) else None
            if not isinstance(name, str) or not re.fullmatch("[a-z][a-z0-9_-]{0,47}", name):
                raise ContractMismatch("Invalid MCP tool name")
            if name in result:
                raise ContractMismatch(f"Duplicate MCP tool: {name}")
            result[name] = entry
        return result

    expected, actual = index(declared), index(advertised)
    differences = []
    if missing := sorted(expected.keys() - actual.keys()):
        differences.append("missing: " + ", ".join(missing))
    if extra := sorted(actual.keys() - expected.keys()):
        differences.append("unexpected: " + ", ".join(extra))
    for name in sorted(expected.keys() & actual.keys()):
        for field in ("inputSchema", "outputSchema"):
            # Object key order is immaterial. JSON booleans must remain distinct from numbers.
            left = json.dumps(expected[name].get(field), sort_keys=True)
            right = json.dumps(actual[name].get(field), sort_keys=True)
            if left != right:
                differences.append(f"{name}.{field}")
    if differences:
        raise ContractMismatch("MCP contract mismatch: " + "; ".join(differences))
    return sorted(expected)
