from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import uuid


class AppError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = False, task_id=None,
                 scope=None, recovery=None, stream_id=None, capability=None, run_id=None, retry_after_ms=None):
        super().__init__(message)
        self.code, self.retryable, self.task_id = code, retryable, task_id
        self.scope, self.recovery = scope, recovery
        self.retry_after_ms = retry_after_ms
        self.stream_id, self.capability, self.run_id = stream_id, capability, run_id

    def result(self):
        return {"code": self.code, "message": str(self), "retryable": self.retryable,
                **({"task_id": self.task_id} if self.task_id else {}),
                **{key: getattr(self, key) for key in
                   ("scope", "recovery", "stream_id", "capability", "run_id", "retry_after_ms")
                   if getattr(self, key) is not None}}


@dataclass(frozen=True)
class CallContext:
    invocation_id: str
    session_id: str | None = None
    turn_id: str | None = None
    input_generation: int | None = None
    call_id: str | None = None

    @classmethod
    def new(cls):
        return cls(uuid.uuid4().hex)

    @classmethod
    def from_mcp(cls, meta):
        if meta is None:
            return cls.new()
        value = meta.model_dump().get("com.vita/execution")
        if value is None:
            return cls.new()
        if not isinstance(value, dict) or value.get("version") != 1:
            raise AppError("INVALID_CONTEXT", "unsupported execution context")
        for key in ("session_id", "turn_id", "call_id"):
            if value.get(key) is not None and (not isinstance(value[key], str) or not 1 <= len(value[key]) <= 256):
                raise AppError("INVALID_CONTEXT", "invalid execution identity")
        generation = value.get("input_generation")
        if generation is not None and (type(generation) is not int or not 0 <= generation < 2**64):
            raise AppError("INVALID_CONTEXT", "invalid input generation")
        return cls(uuid.uuid4().hex, value.get("session_id"), value.get("turn_id"),
                   generation, value.get("call_id"))


def read_json(path: Path, maximum: int):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def invalid(_):
        raise ValueError("non-finite JSON number")

    with path.open("rb") as stream:
        content = stream.read(maximum + 1)
    if len(content) > maximum:
        raise ValueError("JSON file exceeds size limit")
    return json.loads(content, object_pairs_hook=unique, parse_constant=invalid)


@dataclass(frozen=True)
class HttpService:
    protocol: str
    exposure: str
    listen_host: str
    listen_port: int
    base_path: str
    instance_id: str
    generation: int


@dataclass(frozen=True)
class HttpServiceState:
    name: str
    instance_id: str
    generation: int
    state: str


@dataclass(frozen=True)
class Runtime:
    app_id: str
    app_version: str
    installation_id: str
    run_id: str
    generation: int
    resources: Path
    data: Path
    temp: Path
    broker_socket: Path
    mcp_host: str
    mcp_port: int
    mcp_path: str
    credential: str

    data_socket: Path = Path("/run/vbot-app/data.sock")
    capabilities: dict = field(default_factory=dict)
    data_control_socket: Path = Path("/run/vbot-app/data-control.sock")

    services: dict[str, HttpService] = field(default_factory=dict)

    async def service_state(self, name: str) -> HttpServiceState:
        """Query this run's HTTP route registration at the host gateway."""
        from .broker import Robot
        result = await Robot(self).call("runtime.service_state", {"name": name}, CallContext.new(), timeout=5)
        return HttpServiceState(**result)

    async def ready(self):
        from .broker import Robot
        return await Robot(self).call("runtime.ready", {}, CallContext.new(), timeout=5)

    @classmethod
    def from_env(cls):
        name = os.environ.get("VBOT_APP_RUNTIME_CONFIG")
        if not name:
            raise AppError("CONFIG_MISSING", "VBOT_APP_RUNTIME_CONFIG is required")
        return cls.load(Path(name))

    @classmethod
    def load(cls, path: Path):
        try:
            value = read_json(path, 65536)
            required = {"runtime_config_version", "app_id", "app_version", "installation_id", "run_id",
                        "generation", "config_revision", "paths", "platform", "services", "capabilities"}
            if not isinstance(value, dict) or value.keys() != required:
                raise ValueError("unsupported runtime fields")
            if type(value["runtime_config_version"]) is not int or value["runtime_config_version"] != 2:
                raise ValueError("unsupported runtime version")
            for key in ("generation", "config_revision"):
                if type(value[key]) is not int or value[key] != 1:
                    raise ValueError(f"unsupported {key}")
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", value["app_id"]):
                raise ValueError("invalid app_id")
            if not isinstance(value["app_version"], str) or not value["app_version"]:
                raise ValueError("invalid app_version")
            for key in ("installation_id", "run_id"):
                if not isinstance(value[key], str) or not re.fullmatch(r"[0-9a-f]{32}", value[key]):
                    raise ValueError(f"invalid {key}")
            if value["paths"] != {"resources": "/app/resources", "data": "/data", "temp": "/tmp"}:
                raise ValueError("unsupported sandbox paths")
            if value["platform"] != {"broker_socket": "/run/vbot-app/broker.sock", "data_socket": "/run/vbot-app/data.sock", "data_control_socket": "/run/vbot-app/data-control.sock", "broker_api": "vpp-2"}:
                raise ValueError("unsupported Broker path")
            services = value["services"]
            if not isinstance(services, dict) or len(services) > 2:
                raise ValueError("at most one public HTTP service and one internal MCP service are supported")
            web = {}
            mcp = {}
            for name, service in services.items():
                if not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", name) or not isinstance(service, dict):
                    raise ValueError("invalid service")
                if service.get("protocol") == "http":
                    if web:
                        raise ValueError("at most one public HTTP service is supported per App")
                    entry = HttpService(**service)
                    if (entry.exposure != "lan" or entry.listen_host != "0.0.0.0" or
                            type(entry.listen_port) is not int or not 1024 <= entry.listen_port <= 65535 or
                            entry.base_path != f"/apps/{value['app_id']}/{name}/" or
                            entry.instance_id != value["run_id"] or entry.generation != value["generation"]):
                        raise ValueError("invalid HTTP service configuration")
                    web[name] = entry
                else:
                    mcp[name] = service
            if len(mcp) > 1:
                raise ValueError("at most one internal MCP service is supported")
            services = mcp
            capabilities = value["capabilities"]
            if (not isinstance(capabilities, dict) or capabilities.get("runtime_api") != "vpp-2"
                    or capabilities.get("broker_api") != "vpp-2"
                    or capabilities.get("runtime_profile") != "python310-s100-v1"):
                raise ValueError("unsupported SDK/runtime contract")
            if not services:
                return cls(value["app_id"], value["app_version"], value["installation_id"], value["run_id"],
                           value["generation"], Path("/app/resources"), Path("/data"), Path("/tmp"),
                           Path("/run/vbot-app/broker.sock"), "", 0, "", "", capabilities=capabilities, services=web)
            service = next(iter(services.values()))
            expected = {"protocol", "listen_host", "listen_port", "path", "credential_file"}
            if not isinstance(service, dict) or service.keys() != expected:
                raise ValueError("invalid service fields")
            if (service["protocol"] != "streamable-http" or service["listen_host"] != "0.0.0.0"
                    or service["path"] != "/mcp"
                    or service["credential_file"] != "/run/vbot-app/mcp-credential"
                    or type(service["listen_port"]) is not int or not 1024 <= service["listen_port"] <= 65535):
                raise ValueError("unsupported MCP service configuration")
            with Path(service["credential_file"]).open("rb") as stream:
                credential = stream.read(65)
            if len(credential) != 64 or not re.fullmatch(rb"[0-9a-f]{64}", credential):
                raise ValueError("invalid run credential")
            return cls(value["app_id"], value["app_version"], value["installation_id"], value["run_id"],
                       value["generation"], Path("/app/resources"), Path("/data"), Path("/tmp"),
                       Path("/run/vbot-app/broker.sock"), service["listen_host"], service["listen_port"],
                       service["path"], credential.decode("ascii"), capabilities=capabilities, services=web)
        except (OSError, ValueError, TypeError, KeyError, RecursionError) as error:
            raise AppError("CONFIG_INVALID", str(error)) from error
