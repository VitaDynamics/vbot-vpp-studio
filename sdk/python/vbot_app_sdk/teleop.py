"""Arrival-time joystick input under platform arbitration."""
from __future__ import annotations
import asyncio
import json
import math
import struct
import time
from . import _transport
from .broker import _with_timeout
from .runtime import AppError

_HEADER = struct.Struct("!4sQI")
_MAX_AXIS = 1.0
_DEADZONE = 0.12
_MIN_MAX_HZ = 10.0
_DEFAULT_MAX_HZ = 50.0
_RATE_BURST = 2.0
_ACK = ("ACCEPTED_LOCAL", "BAD_FRAME", "TELEOP_PREEMPTED", "TELEOP_ENDED",
        "CAPABILITY_UNAVAILABLE", "RUN_REVOKED", "RATE_LIMITED")
_REASON_ERROR = {
    "manual_override": "TELEOP_PREEMPTED",
    "app_agent_unavailable": "CAPABILITY_UNAVAILABLE",
    "run_revoked": "RUN_REVOKED",
    "task_cancelled": "TASK_CANCELLED",
}
_TERMINAL_CODES = frozenset((
    "TELEOP_PREEMPTED",
    "TELEOP_ENDED",
    "CAPABILITY_UNAVAILABLE",
    "RUN_REVOKED",
    "TASK_CANCELLED",
))


class Teleop:
    def __init__(self, robot):
        self.robot = robot

    def session(self, task_id, ctx):
        """Acquire normalized joystick input in [-1, 1]. Acquisition never requests stand-up."""
        return TeleopSession(self.robot, ctx, {"task_id": task_id})


class TeleopSession:
    def __init__(self, robot, ctx, parameters):
        self.robot, self.ctx, self.parameters = robot, ctx, parameters
        self.teleop_id = None
        self.limits = {}
        self._reader = self._writer = self._heartbeat = None
        self._lock = asyncio.Lock()
        self._sequence = 0
        self._error = None
        self._closed = False
        self._stop_order = 0
        self._call_order = 0
        self._last_user_set = 0.0
        self._rate_tokens = _RATE_BURST
        self._rate_refill = None
        self._last_nonzero = False

    async def _call(self, method, *, timeout=3):
        return await self.robot.call(method, {"teleop_id": self.teleop_id}, self.ctx, timeout=timeout)

    async def _disconnect_error(self):
        if self.teleop_id is not None:
            try:
                state = await _with_timeout(self._call("teleop.state", timeout=1), 1.0)
            except AppError as error:
                if error.code in _TERMINAL_CODES:
                    return error
                state = None
            except Exception:
                state = None
            if isinstance(state, dict) and state.get("phase") == "ENDED":
                reason = state.get("reason") or ""
                if reason != "disconnected":
                    code = _REASON_ERROR.get(reason, "TELEOP_ENDED")
                    message = f"teleop session ended: {reason}" if reason else "teleop session ended"
                    return AppError(code, message)
        return AppError("BROKER_UNAVAILABLE", "teleop stream disconnected")

    async def __aenter__(self):
        if self.teleop_id is not None or self._closed:
            raise AppError("BAD_REQUEST", "teleop context cannot be reused")
        try:
            acquire_task = asyncio.create_task(
                self.robot.call("teleop.acquire", self.parameters, self.ctx, timeout=4)
            )
            try:
                result = await acquire_task
            except BaseException:
                if (acquire_task.done() and not acquire_task.cancelled()
                        and acquire_task.exception() is None):
                    res = acquire_task.result()
                    if isinstance(res, dict) and res.get("teleop_id"):
                        self.teleop_id = res["teleop_id"]
                else:
                    acquire_task.cancel()
                    try:
                        await asyncio.shield(asyncio.gather(acquire_task, return_exceptions=True))
                    except BaseException:
                        pass
                raise
            self.teleop_id, self.limits = result["teleop_id"], result["limits"]
            max_hz = self.limits.get("max_hz", _DEFAULT_MAX_HZ)
            if (type(max_hz) not in (int, float) or not math.isfinite(max_hz)
                    or max_hz < _MIN_MAX_HZ - 1e-7 or max_hz > _DEFAULT_MAX_HZ + 1e-7):
                raise AppError("BROKER_PROTOCOL", "invalid teleop max_hz limit")
            endpoint = self.robot.runtime.broker_socket.with_name("teleop.sock")
            self._reader, self._writer = await _transport.connect(self.robot.runtime, endpoint)
            envelope = {"broker_api_version": 2, "run_id": self.robot.runtime.run_id,
                        "invocation_id": self.ctx.invocation_id, "method": "teleop.attach",
                        "params": {"teleop_id": self.teleop_id}}
            self._writer.write((json.dumps(envelope) + "\n").encode())
            await self._writer.drain()
            response = json.loads(await _with_timeout(self._reader.readline(), 2))
            if not response.get("ok"):
                error = response.get("error", response)
                raise AppError(error.get("code", "BROKER_PROTOCOL"), error.get("message", "teleop attach failed"))
            await self.stop()
            self._heartbeat = asyncio.create_task(self._keepalive())
            return self
        except BaseException:
            # Never cancel the shared robot task when just this acquisition fails.
            await asyncio.shield(self.release())
            raise

    async def __aexit__(self, exc_type, exc, tb):
        await asyncio.shield(self.release())

    async def _keepalive(self):
        try:
            while True:
                await asyncio.sleep(.25)
                async with self._lock:
                    if self._closed:
                        return
                    if time.monotonic() - self._last_user_set >= .2:
                        try:
                            await self._send_locked((0.0, 0.0, 0.0))
                        except AppError as error:
                            if error.code == "RATE_LIMITED":
                                continue
                            raise
        except asyncio.CancelledError:
            raise
        except Exception as error:
            self._error = error
            if self._writer:
                self._writer.close()

    async def _exchange(self, frame):
        self._writer.write(frame)
        await self._writer.drain()
        return await self._reader.readexactly(20)

    async def _send_locked(self, values):
        if self._error:
            raise self._error
        if self._closed or not self._writer:
            raise AppError("TELEOP_ENDED", "teleop session is closed")
        is_zero = all(v == 0 for v in values)
        max_hz = float(self.limits.get("max_hz", _DEFAULT_MAX_HZ))
        now = time.monotonic()
        if self._rate_refill is not None:
            dt = now - self._rate_refill
            if dt > 0:
                self._rate_tokens = min(_RATE_BURST, self._rate_tokens + dt * max_hz)
        self._rate_refill = now
        stop_exempt = is_zero and self._last_nonzero
        if not stop_exempt:
            if self._rate_tokens < 1.0:
                raise AppError("RATE_LIMITED", "teleop frame rate exceeds limit")
            self._rate_tokens -= 1.0
        self._sequence += 1
        sequence = self._sequence
        payload = struct.pack("!fff", *values)
        frame = _HEADER.pack(b"VDRV", sequence, 12) + payload
        exchange = asyncio.create_task(self._exchange(frame))
        try:
            # Python 3.10 wait_for can swallow external cancellation when
            # `exchange` completes concurrently; asyncio.wait preserves it.
            done, _ = await asyncio.wait({exchange}, timeout=1.5)
            if not done:
                raise asyncio.TimeoutError
            reply = exchange.result()
        except asyncio.CancelledError:
            try:
                done, _ = await asyncio.wait({exchange}, timeout=0.2)
                if not done:
                    raise asyncio.TimeoutError
                reply = exchange.result()
            except BaseException:
                exchange.cancel()
                self._writer.close()
                self._error = AppError("BROKER_UNAVAILABLE",
                                       "teleop stream closed after send cancellation")
                try:
                    await asyncio.shield(asyncio.gather(exchange, return_exceptions=True))
                except BaseException:
                    pass
                raise asyncio.CancelledError from None
            else:
                tag, returned, size = _HEADER.unpack(reply[:16])
                status, = struct.unpack("!I", reply[16:])
                if tag != b"VDAK" or returned != sequence or size != 4 or status >= len(_ACK):
                    self._writer.close()
                    self._error = AppError("BROKER_PROTOCOL", "invalid teleop acknowledgement")
                elif status == 0:
                    self._last_nonzero = not is_zero
                raise
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError) as error:
            exchange.cancel()
            await asyncio.gather(exchange, return_exceptions=True)
            self._writer.close()
            self._error = await self._disconnect_error()
            raise self._error from error
        tag, returned, size = _HEADER.unpack(reply[:16])
        status, = struct.unpack("!I", reply[16:])
        if tag != b"VDAK" or returned != sequence or size != 4 or status >= len(_ACK):
            self._writer.close()
            self._error = AppError("BROKER_PROTOCOL", "invalid teleop acknowledgement")
            raise self._error
        if status:
            raise AppError(_ACK[status], "teleop frame rejected; query session state")
        self._last_nonzero = not is_zero
        return {"status": "ACCEPTED_LOCAL", "sequence": sequence}

    async def set(self, *, vx=0.0, vy=0.0, wz=0.0):
        """Publish one input; acknowledgement is not remote adoption or motion."""
        values = (vx, vy, wz)
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
            raise AppError("BAD_REQUEST", "teleop axes must be finite numbers")
        if math.hypot(vx, vy) > _MAX_AXIS + 1e-7 or abs(wz) > _MAX_AXIS + 1e-7:
            raise AppError("BAD_REQUEST", "teleop axes exceed normalized limit 1.0")
        values = tuple(0.0 if abs(v) < _DEADZONE else float(v) for v in values)
        self._call_order += 1
        order = self._call_order
        async with self._lock:
            if order <= self._stop_order:
                raise AppError("BAD_FRAME", "teleop update predates stop")
            result = await self._send_locked(values)
            self._last_user_set = time.monotonic()
            return result

    async def stop(self):
        """Send zero, retaining the session. This does not bypass remote backlog."""
        async with self._lock:
            self._stop_order = self._call_order
            result = await self._send_locked((0.0, 0.0, 0.0))
            self._last_user_set = time.monotonic()
            return result

    async def state(self):
        return await self._call("teleop.state")

    async def move_for(self, *, vx=0.0, vy=0.0, wz=0.0, duration_ms):
        if type(duration_ms) is not int or duration_ms < 1:
            raise AppError("BAD_REQUEST", "move duration must be a positive integer")
        values = (vx, vy, wz)
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
            raise AppError("BAD_REQUEST", "teleop axes must be finite numbers")
        if math.hypot(vx, vy) > _MAX_AXIS + 1e-7 or abs(wz) > _MAX_AXIS + 1e-7:
            raise AppError("BAD_REQUEST", "teleop axes exceed normalized limit 1.0")
        max_hz = float(self.limits.get("max_hz", _DEFAULT_MAX_HZ))
        interval = max(0.05, (1.05 / max_hz) if max_hz > 0 else 0.05)
        is_zero_cmd = all(abs(v) < _DEADZONE for v in values)
        loop = asyncio.get_running_loop()
        until = loop.time() + duration_ms / 1000
        failed = False
        try:
            while loop.time() < until:
                next_tick = loop.time() + interval
                await self.set(vx=vx, vy=vy, wz=wz)
                sleep_for = min(next_tick, until) - loop.time()
                if sleep_for > 0:
                    await asyncio.sleep(sleep_for)
        except BaseException:
            failed = True
            raise
        finally:
            try:
                await asyncio.shield(self.stop())
            except AppError as error:
                if (is_zero_cmd or not self._last_nonzero) and error.code == "RATE_LIMITED":
                    pass
                else:
                    await asyncio.shield(self.release())
                    if not failed:
                        raise

    async def release(self):
        async with self._lock:
            if self._closed:
                return
            self._closed = True
        if self._heartbeat:
            self._heartbeat.cancel()
            await asyncio.gather(self._heartbeat, return_exceptions=True)
            self._heartbeat = None
        try:
            if self.teleop_id is not None:
                await self._call("teleop.release")
        except Exception:
            pass  # One best-effort release, plus EOF and receiver no-frame timeout.
        finally:
            if self._writer:
                self._writer.close()
                try:
                    await self._writer.wait_closed()
                except OSError:
                    pass
