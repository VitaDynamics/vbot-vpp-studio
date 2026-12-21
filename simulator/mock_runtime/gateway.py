"""Simulated 9080 LAN reverse-proxy gateway for VPP local simulation.

Mirrors the device HTTP gateway contract:
- Public URL prefix: http://127.0.0.1:<port>/apps/<app_id>/<service_name>/
- Strips the /apps/<app_id>/<service_name> prefix before forwarding to the app backend.
- Probes GET / on the backend (status < 500) before marking the route registered.
- Returns 503 when the app is not ready / stopped and 404 for unknown routes (including
  root-absolute /api/... requests from buggy frontends that forgot relative ./api/...).
- Streams responses chunk-by-chunk so SSE (text/event-stream) works transparently.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any


@dataclass
class GatewayRoute:
    app_id: str
    service_name: str
    base_path: str  # e.g. "/apps/my-app/web"
    backend_host: str
    backend_port: int
    state: str = "pending"  # "pending" | "registered" | "stopped"

    @property
    def service_state(self) -> str:
        """Translate internal proxy states to runtime.service_state wire values."""
        return {"pending": "preparing", "registered": "ready", "stopped": "revoked"}[self.state]


class SimHttpGateway:
    """Pure-stdlib asyncio HTTP/1.1 reverse proxy emulating the device :9080 gateway."""

    def __init__(self, *, host: str = "127.0.0.1", port: int = 0) -> None:
        self.host = host
        self._requested_port = port
        self.port: int = 0
        self._server: asyncio.AbstractServer | None = None
        self._clients: dict[asyncio.Task, asyncio.StreamWriter] = {}
        self._routes: dict[str, GatewayRoute] = {}  # base_path -> GatewayRoute

    def register_route(
        self,
        app_id: str,
        service_name: str,
        backend_host: str,
        backend_port: int,
        *,
        state: str = "pending",
    ) -> GatewayRoute:
        base_path = f"/apps/{app_id}/{service_name}"
        route = GatewayRoute(
            app_id=app_id,
            service_name=service_name,
            base_path=base_path,
            backend_host=backend_host,
            backend_port=backend_port,
            state=state,
        )
        self._routes[base_path] = route
        return route

    def set_route_state(self, base_path: str, state: str) -> None:
        route = self._routes.get(base_path)
        if route is not None:
            route.state = state

    def route_url(self, app_id: str, service_name: str) -> str:
        return f"http://{self.host}:{self.port}/apps/{app_id}/{service_name}/"

    async def probe_route(self, base_path: str, *, timeout: float = 2.0) -> bool:
        """Probe backend GET / and mark route registered if HTTP status < 500."""
        route = self._routes.get(base_path)
        if route is None or route.state == "stopped":
            return False
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(route.backend_host, route.backend_port),
                timeout=timeout,
            )
            try:
                req = (
                    f"GET / HTTP/1.1\r\n"
                    f"Host: {route.backend_host}:{route.backend_port}\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
                writer.write(req)
                await writer.drain()
                status_line = await asyncio.wait_for(reader.readline(), timeout=timeout)
                parts = status_line.decode("latin1", errors="replace").split()
                if (len(parts) >= 2 and parts[0].startswith("HTTP/") and parts[1].isdigit()
                        and 100 <= int(parts[1]) < 500 and route.state != "stopped"
                        and self._routes.get(base_path) is route):
                    route.state = "registered"
                    return True
            finally:
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
        except (OSError, asyncio.TimeoutError):
            pass
        return False

    async def start(self) -> "SimHttpGateway":
        self._server = await asyncio.start_server(
            self._accept, self.host, self._requested_port
        )
        sock = self._server.sockets[0]
        self.port = int(sock.getsockname()[1])
        return self

    def _accept(self, reader, writer):
        if self._server is None or not self._server.is_serving():
            writer.close()
            return
        task = asyncio.create_task(self._handle_client(reader, writer))
        self._clients[task] = writer
        task.add_done_callback(self._clients.pop)

    async def stop(self) -> None:
        for route in self._routes.values():
            route.state = "stopped"
        if self._server is not None:
            self._server.close()
            clients = dict(self._clients)
            # A cancelled handler may never start, or be awaiting backend cleanup.
            # Close the accepted socket before cancellation so wait_closed can finish.
            for task, writer in clients.items():
                writer.close()
                task.cancel()
            await asyncio.gather(*clients, return_exceptions=True)
            try:
                await self._server.wait_closed()
            except OSError:
                pass
            self._server = None

    def _match_route(self, raw_target: str) -> tuple[GatewayRoute | None, str]:
        path_only, sep, query = raw_target.partition("?")
        for base, route in self._routes.items():
            if path_only == base:
                return route, ""  # caller redirects to base + "/"
            if path_only.startswith(base + "/"):
                stripped = path_only[len(base):]  # starts with "/"
                if sep:
                    stripped = f"{stripped}?{query}"
                return route, stripped
        return None, ""

    async def _send_simple(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        body: bytes,
        *,
        content_type: str = "application/json; charset=utf-8",
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        hdrs = [
            f"HTTP/1.1 {status} {reason}",
            f"Content-Type: {content_type}",
            f"Content-Length: {len(body)}",
            "Connection: close",
        ]
        if extra_headers:
            for k, v in extra_headers:
                hdrs.append(f"{k}: {v}")
        writer.write(("\r\n".join(hdrs) + "\r\n\r\n").encode("latin1") + body)
        await writer.drain()

    async def _handle_client(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        backend_writer: asyncio.StreamWriter | None = None
        try:
            req_line = await asyncio.wait_for(reader.readline(), timeout=10.0)
            if not req_line:
                return
            parts = req_line.decode("latin1", errors="replace").strip().split(" ", 2)
            if len(parts) < 3:
                await self._send_simple(writer, 400, "Bad Request", b'{"code":"BAD_REQUEST"}')
                return
            method, target, version = parts

            # Read request headers
            headers: list[tuple[str, str]] = []
            content_length = 0
            is_chunked = False
            while True:
                hline = await asyncio.wait_for(reader.readline(), timeout=10.0)
                if hline in (b"\r\n", b"\n", b""):
                    break
                decoded = hline.decode("latin1", errors="replace").rstrip("\r\n")
                if ":" in decoded:
                    k, v = decoded.split(":", 1)
                    kl = k.strip().lower()
                    vs = v.strip()
                    if kl == "content-length" and vs.isdigit():
                        content_length = int(vs)
                    elif kl == "transfer-encoding" and "chunked" in vs.lower():
                        is_chunked = True
                    headers.append((k.strip(), vs))

            # Read optional request body
            body = b""
            if content_length > 0:
                body = await asyncio.wait_for(reader.readexactly(content_length), timeout=15.0)
            elif is_chunked:
                chunks = []
                while True:
                    sz_line = await asyncio.wait_for(reader.readline(), timeout=10.0)
                    sz = int(sz_line.strip().split(b";", 1)[0], 16)
                    if sz == 0:
                        await reader.readline()
                        break
                    chunks.append(await asyncio.wait_for(reader.readexactly(sz), timeout=10.0))
                    await reader.readexactly(2)
                body = b"".join(chunks)

            route, stripped_target = self._match_route(target)
            if route is None:
                msg = (
                    f'{{"code":"NOT_FOUND","message":"No VPP HTTP service mounted at {target}. '
                    f'Use /apps/<app_id>/web/ and relative ./api/... URLs."}}'
                ).encode("utf-8")
                await self._send_simple(writer, 404, "Not Found", msg)
                return

            if stripped_target == "":
                # Redirect /apps/<id>/<svc> -> /apps/<id>/<svc>/ so relative ./api/ resolves properly
                _, sep, query = target.partition("?")
                loc = route.base_path + "/" + (f"?{query}" if sep else "")
                await self._send_simple(
                    writer, 308, "Permanent Redirect", b"",
                    content_type="text/plain",
                    extra_headers=[("Location", loc)],
                )
                return

            if route.state != "registered":
                msg = (
                    f'{{"code":"SERVICE_UNAVAILABLE","state":"{route.state}",'
                    f'"message":"Service route is not registered yet or has stopped"}}'
                ).encode("utf-8")
                await self._send_simple(writer, 503, "Service Unavailable", msg)
                return

            # Open backend connection and forward stripped request
            try:
                b_reader, backend_writer = await asyncio.wait_for(
                    asyncio.open_connection(route.backend_host, route.backend_port),
                    timeout=5.0,
                )
            except (OSError, asyncio.TimeoutError):
                await self._send_simple(
                    writer, 503, "Service Unavailable",
                    b'{"code":"SERVICE_UNAVAILABLE","message":"Backend connection failed"}',
                )
                return

            fwd_headers = []
            for k, v in headers:
                kl = k.lower()
                if kl in ("connection", "transfer-encoding", "content-length", "host"):
                    continue
                fwd_headers.append(f"{k}: {v}")
            fwd_headers.append(f"Host: {route.backend_host}:{route.backend_port}")
            fwd_headers.append(f"X-Forwarded-Prefix: {route.base_path}")
            fwd_headers.append("Connection: close")
            if body or method in ("POST", "PUT", "PATCH"):
                fwd_headers.append(f"Content-Length: {len(body)}")

            head_bytes = (
                f"{method} {stripped_target} {version}\r\n"
                + "\r\n".join(fwd_headers)
                + "\r\n\r\n"
            ).encode("latin1")
            backend_writer.write(head_bytes + body)
            await backend_writer.drain()

            # Stream backend response verbatim chunk-by-chunk (supports SSE & binary)
            while True:
                chunk = await b_reader.read(16384)
                if not chunk:
                    break
                writer.write(chunk)
                await writer.drain()
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError, OSError, ValueError):
            pass
        finally:
            if backend_writer is not None and not backend_writer.is_closing():
                backend_writer.close()
                try:
                    await backend_writer.wait_closed()
                except OSError:
                    pass
            if not writer.is_closing():
                writer.close()
                try:
                    await writer.wait_closed()
                except OSError:
                    pass
