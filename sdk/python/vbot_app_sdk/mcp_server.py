"""Standard MCP transport with a mandatory per-run bearer credential."""

from contextlib import asynccontextmanager
import hmac
import inspect
import re
import json
import jsonschema

from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, Tool
from starlette.applications import Starlette
from starlette.routing import Route
import uvicorn

from .runtime import AppError, CallContext


def application(runtime, tools, handlers, *, on_shutdown=None):
    """Serve App-owned tool definitions and (arguments, CallContext) handlers.

    Handlers may be synchronous or async and return a JSON object. AppError is
    returned as an MCP business error. The optional shutdown hook owns App work.
    """
    definitions = [Tool(**entry) for entry in tools]
    names = [entry.name for entry in definitions]
    handlers = dict(handlers)
    if (len(names) > 64 or len(set(names)) != len(names)
            or any(not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name) for name in names)
            or set(names) != set(handlers) or any(not callable(h) for h in handlers.values())):
        raise ValueError("tool definitions require unique names and matching callable handlers")
    if on_shutdown is not None and not callable(on_shutdown):
        raise ValueError("on_shutdown must be callable")
    validators, outputs = {}, {}
    for entry in definitions:
        if entry.inputSchema.get("type") != "object" or entry.inputSchema.get("additionalProperties") is not False:
            raise ValueError("tool input schema must be a closed object")
        jsonschema.Draft202012Validator.check_schema(entry.inputSchema)
        validators[entry.name] = jsonschema.Draft202012Validator(entry.inputSchema)
        if entry.outputSchema is not None:
            if entry.outputSchema.get("type") != "object":
                raise ValueError("tool output schema must describe an object")
            jsonschema.Draft202012Validator.check_schema(entry.outputSchema)
            outputs[entry.name] = jsonschema.Draft202012Validator(entry.outputSchema)
    server = Server(runtime.app_id, version=runtime.app_version)

    @server.list_tools()
    async def list_tools():
        return definitions

    @server.call_tool(validate_input=False)
    async def call_tool(name, arguments):
        try:
            if name not in validators:
                raise AppError("UNKNOWN_TOOL", "unknown App tool")
            try:
                validators[name].validate(arguments)
            except jsonschema.ValidationError as error:
                raise AppError("INVALID_ARGUMENT", error.message) from error
            value = handlers[name](arguments, CallContext.from_mcp(server.request_context.meta))
            if inspect.isawaitable(value):
                value = await value
            if not isinstance(value, dict):
                raise AppError("INVALID_RESULT", "tool handler must return a JSON object")
            if name in outputs:
                try:
                    outputs[name].validate(value)
                except jsonschema.ValidationError as error:
                    raise AppError("INVALID_RESULT", error.message) from error
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
                                  structuredContent=value, isError=False)
        except AppError as error:
            value = error.result()
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(value, ensure_ascii=False))],
                                  structuredContent=value, isError=True)

    manager = StreamableHTTPSessionManager(
        app=server, json_response=True, stateless=False, max_sessions=16, session_idle_timeout=300,
        max_request_body_size=65536,
        # Requests are authenticated and the platform publishes this port only
        # to the Harness/manager. The wrapper also rejects browser Origin.
        security_settings=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    @asynccontextmanager
    async def lifespan(_):
        async with manager.run():
            try:
                yield
            finally:
                if on_shutdown is not None:
                    result = on_shutdown()
                    if inspect.isawaitable(result):
                        await result

    # Route's ASGI app interface preserves the SDK's streaming/cancellation
    # behavior; no JSON-RPC or SSE implementation lives here.
    class Stream:
        async def __call__(self, scope, receive, send):
            await manager.handle_request(scope, receive, send)

    inner = Starlette(routes=[Route(runtime.mcp_path, endpoint=Stream(), methods=["GET", "POST", "DELETE"])],
                      lifespan=lifespan)

    class Authenticated:
        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                return await inner(scope, receive, send)
            pairs = scope.get("headers", [])
            headers = {name.lower(): value for name, value in pairs}
            authorizations = [value for name, value in pairs if name.lower() == b"authorization"]
            expected = ("Bearer " + runtime.credential).encode("ascii")
            allowed = len(authorizations) == 1 and hmac.compare_digest(authorizations[0], expected)
            if b"origin" in headers or not allowed:
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store")]})
                await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
                return
            return await inner(scope, receive, send)

    return Authenticated()


def serve(runtime, tools, handlers, *, on_shutdown=None):
    uvicorn.run(application(runtime, tools, handlers, on_shutdown=on_shutdown), host=runtime.mcp_host, port=runtime.mcp_port,
                access_log=False, log_level="warning", timeout_graceful_shutdown=10)
