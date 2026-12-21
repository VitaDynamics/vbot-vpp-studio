"""Registered read-only device data and bounded binary receive sessions."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass, replace
import uuid
import json
import struct
import weakref
import time

from . import _transport
from .runtime import AppError, CallContext

_HEADER = struct.Struct("!4sIIII16sQQII")
_MAX_METADATA = 49152


class Record(dict):
    """Schema field names are preserved, including optional/missing fields."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as error:
            raise AttributeError(name) from error


def _record(value):
    if isinstance(value, dict):
        return Record({k: _record(v) for k, v in value.items()})
    if isinstance(value, list):
        return [_record(v) for v in value]
    return value


@dataclass(frozen=True)
class Sample:
    value: Record
    metadata: Record

    @property
    def validity(self):
        return self.metadata.get("validity", "unknown")


class Frame:
    """A received frame owns its bytes. Retain across contexts with copy()."""

    def __init__(self, metadata, payload):
        self.metadata = _record(metadata)
        self.payload = memoryview(payload)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        self.payload.release()

    def copy(self):
        return bytes(self.payload)


class _EventChannel:
    """One bounded state/event receive connection per Robot/run."""

    def __init__(self, robot):
        self.robot = robot
        self.sessions = {}
        self.lock = asyncio.Lock()
        self.writer = self.reader_task = None
        self.epoch = None

    async def attach(self, session):
        async with self.lock:
            if self.writer is None or self.writer.is_closing():
                handle = await self.robot.call("data.events_open", {}, CallContext.new(), timeout=5)
                reader, writer = await asyncio.wait_for(_transport.connect(
                    self.robot.runtime, self.robot.runtime.data_socket, limit=_MAX_METADATA + _HEADER.size), 5)
                try:
                    writer.write(json.dumps({"channel": "events", "credential": handle["credential"],
                                             "event_epoch": handle["event_epoch"]}).encode()+b"\n")
                    await writer.drain()
                    response = json.loads(await asyncio.wait_for(reader.readline(), 5))
                    if response != {"ok": True, "event_epoch": handle["event_epoch"]}:
                        raise AppError("DATA_PROTOCOL", "event channel was not admitted")
                except BaseException:
                    writer.close()
                    await writer.wait_closed()
                    raise
                self.writer, self.epoch = writer, handle["event_epoch"]
                self.reader_task = asyncio.create_task(self._read(reader, writer))
            identity = session.handle["stream_id"]
            self.sessions[identity] = session
            try:
                await self.robot.call("data.subscription_attach", {
                    "stream_id": identity, "credential": session.handle["attach_credential"],
                    "event_epoch": self.epoch}, CallContext.new(), timeout=5)
            except BaseException:
                self.sessions.pop(identity, None)
                if not self.sessions:
                    await self._close()
                raise

    async def detach(self, session):
        async with self.lock:
            self.sessions.pop(session.handle["stream_id"], None)
            if not self.sessions:
                await self._close()

    async def _close(self):
        writer, self.writer = self.writer, None
        task, self.reader_task = self.reader_task, None
        if writer is not None:
            try:
                await self.robot.call("data.events_close", {"event_epoch": self.epoch}, CallContext.new(), timeout=5)
            except AppError:
                pass
            finally:
                writer.close()
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if writer is not None:
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass

    async def _read(self, reader, writer):
        failure = AppError("EVENT_CHANNEL_LOST", "subscription event channel disconnected", retryable=True)
        try:
            while True:
                raw = await reader.readexactly(_HEADER.size)
                magic, version, header_size, metadata_size, payload_size, identity, epoch, sequence, flags, reserved = _HEADER.unpack(raw)
                if (magic != b"VPD2" or version != 2 or header_size != _HEADER.size or reserved
                        or metadata_size > _MAX_METADATA or payload_size or epoch < 1 or flags not in (0, 2)):
                    raise AppError("DATA_PROTOCOL", "invalid event frame header")
                metadata = json.loads(await asyncio.wait_for(reader.readexactly(metadata_size), 2))
                identity = identity.hex()
                if (not isinstance(metadata, dict) or metadata.get("stream_id") != identity
                        or metadata.get("stream_epoch") != epoch or metadata.get("delivery_sequence") != sequence):
                    raise AppError("DATA_PROTOCOL", "event frame identity mismatch")
                session = self.sessions.get(identity)
                if session is None:
                    # A frame already in flight may finish after that subscription closes.
                    continue
                if flags == 2:
                    if sequence != 0:
                        raise AppError("DATA_PROTOCOL", "invalid lifecycle frame sequence")
                    session._receive_event(metadata)
                else:
                    if epoch < max(1, session.epoch) or sequence != session.sequence + 1:
                        raise AppError("DATA_PROTOCOL", "invalid subscription sequence or epoch")
                    session.epoch, session.sequence = epoch, sequence
                    metadata["transport_bytes"] = _HEADER.size + metadata_size
                    session._receive_sample(Sample(_record(metadata.pop("value")), _record(metadata)))
        except asyncio.CancelledError:
            return
        except AppError as error:
            failure = error
        except (OSError, ValueError, KeyError, TypeError, RecursionError, asyncio.IncompleteReadError, asyncio.TimeoutError):
            pass
        finally:
            writer.close()
        for session in list(self.sessions.values()):
            session._fail(failure)


_EVENT_CHANNELS = weakref.WeakValueDictionary()


def _event_channel(robot):
    identity = (asyncio.get_running_loop(), str(robot.runtime.data_socket), getattr(robot.runtime, "run_id", None))
    channel = _EVENT_CHANNELS.get(identity)
    if channel is None:
        channel = _EVENT_CHANNELS[identity] = _EventChannel(robot)
    return channel


class ReceiveSession:
    def __init__(self, robot, method, capability, ctx, **options):
        self.robot, self.method, self.capability, self.ctx = robot, method, capability, ctx
        self.ctx = replace(ctx, invocation_id=f"{time.monotonic_ns():016x}" + uuid.uuid4().hex[:16])
        self.options = {k: v for k, v in options.items() if v is not None}
        self.handle = None
        self._attempted = False
        self.reader = self.writer = None
        self.sequence = 0
        self.epoch = 0
        self._channel = None
        self._samples, self._events = deque(), deque()
        self._sample_changed, self._event_changed = asyncio.Event(), asyncio.Event()
        self._failure = None
        self._ended = self._closed = False
        self._close_task = None
        self._sdk_dropped = self._reported_sdk_dropped = 0
        self._event_sequence = 0
        self._reported_host_dropped = 0
        self._telemetry_task = None
        self._last_report_ns = 0
        self._received_samples = self._received_bytes = 0
        self._latency_buckets = [0] * 16

    def _observe(self, metadata, payload_bytes=0):
        self._received_samples += 1
        self._received_bytes += payload_bytes
        received = metadata.get("host_received_monotonic_ns")
        now = time.monotonic_ns()
        if type(received) is int and 0 < received <= now:
            latency_ms = (now - received) / 1e6
            bounds = (.25, .5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000)
            bucket = next((i for i, upper in enumerate(bounds) if latency_ms <= upper), 15)
            self._latency_buckets[bucket] += 1
        if (now - self._last_report_ns >= 1_000_000_000 and self.handle is not None
                and (self._telemetry_task is None or self._telemetry_task.done())):
            self._last_report_ns = now
            self._telemetry_task = asyncio.create_task(self._report_telemetry())

    async def _report_telemetry(self):
        try:
            await self.robot.call("data.telemetry", {
                "stream_id": self.handle["stream_id"], "samples": self._received_samples,
                "bytes": self._received_bytes, "sdk_dropped": self._sdk_dropped,
                "latency_buckets": list(self._latency_buckets)}, CallContext.new(), timeout=1)
        except (AppError, OSError):
            pass  # Diagnostics must never block or fail the receive path.

    def _receive_sample(self, sample):
        if self._closed or self._ended:
            return
        if len(self._samples) == 4:
            self._samples.popleft()
            self._sdk_dropped += 1
        self._samples.append(sample)
        self._observe(sample.metadata, sample.metadata.get("transport_bytes", 0))
        self._sample_changed.set()

    def _receive_event(self, metadata):
        event = metadata.get("event")
        if not isinstance(event, dict) or type(event.get("sequence")) is not int:
            raise AppError("DATA_PROTOCOL", "invalid lifecycle event")
        event = _record(event)
        event["gap"] = event.sequence != self._event_sequence + 1
        self._event_sequence = event.sequence
        if len(self._events) == 32:
            self._events.popleft()
            if self._events:
                self._events[0]["gap"] = True
        self._events.append(event)
        self._event_changed.set()
        error = metadata.get("error")
        if error:
            self._fail(AppError(error["code"], "subscription ended: " + metadata.get("state", "failed"),
                                retryable=error.get("retryable", False),
                                **{key: error.get(key) for key in ("scope", "recovery", "stream_id", "capability", "run_id")}))
        elif event.get("event") == "closed":
            self._samples.clear()
            self._ended = True
            self._sample_changed.set()

    def _fail(self, error):
        if self._failure is None and not self._closed and not self._ended:
            self._samples.clear()
            self._failure = error
        self._sample_changed.set()
        self._event_changed.set()

    async def _next_sample(self):
        try:
            while not self._closed:
                if self._samples:
                    sample = self._samples.popleft()
                    sample.metadata["sdk_dropped"] = self._sdk_dropped
                    host_dropped = sample.metadata.get("dropped", 0)
                    sample.metadata["gap"] = bool(sample.metadata.get("discontinuity") or
                        host_dropped != self._reported_host_dropped or
                        self._sdk_dropped != self._reported_sdk_dropped)
                    self._reported_host_dropped = host_dropped
                    self._reported_sdk_dropped = self._sdk_dropped
                    return sample
                if self._failure:
                    error = self._failure
                    if error.code == "EVENT_CHANNEL_LOST":
                        try:
                            receipt = await self.state()
                            cause = receipt.get("error") or {}
                            if cause:
                                error = AppError(cause["code"], "subscription ended: " + receipt["state"],
                                                 retryable=cause.get("retryable", False),
                                                 **{key: cause.get(key) for key in ("scope", "recovery", "stream_id", "capability", "run_id")})
                        except AppError:
                            pass
                    raise error
                if self._ended:
                    break
                self._sample_changed.clear()
                # Delivery can be sparse after downsampling even while the
                # upstream is healthy. The host reports source failures on the
                # shared event channel; channel loss and cancellation also wake us.
                await self._sample_changed.wait()
        except asyncio.CancelledError:
            await self.close()
            raise
        except AppError:
            await self.close()
            raise
        raise StopAsyncIteration

    async def __aenter__(self):
        if self._attempted:
            raise AppError("STREAM_CLOSED", "receive session cannot be reopened")
        self._attempted = True
        self.ctx = replace(self.ctx, invocation_id=f"{time.monotonic_ns():016x}" + uuid.uuid4().hex[:16])
        try:
            self.handle = await self.robot.call(self.method, {"capability": self.capability, **self.options}, self.ctx, timeout=7)
            if self.method == "data.subscribe":
                self._channel = _event_channel(self.robot)
                await self._channel.attach(self)
                return self
            self.reader, self.writer = await asyncio.wait_for(
                _transport.connect(self.robot.runtime, self.robot.runtime.data_socket, limit=_MAX_METADATA + _HEADER.size), 5)
            hello = {"stream_id": self.handle["stream_id"], "stream_epoch": self.handle["stream_epoch"],
                     "credential": self.handle["attach_credential"]}
            self.writer.write(json.dumps(hello, separators=(",", ":")).encode() + b"\n")
            await self.writer.drain()
            return self
        except BaseException:
            await self.close()
            raise

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.method == "data.subscribe":
            return await self._next_sample()
        if self.writer is None or self.writer.is_closing():
            raise StopAsyncIteration
        try:
            deadline = None if self.handle["capability"].get("limits", {}).get("source_silence_ms") == 0 else 17
            raw = await asyncio.wait_for(self.reader.readexactly(_HEADER.size), deadline)
            magic, version, header_size, metadata_size, payload_size, identity, epoch, sequence, flags, reserved = _HEADER.unpack(raw)
            maximum = min(self.handle["capability"]["max_bytes"], 4 * 1024 * 1024)
            if (magic != b"VPD2" or version != 2 or header_size != _HEADER.size or reserved
                    or metadata_size > _MAX_METADATA or payload_size > maximum
                    or identity.hex() != self.handle["stream_id"] or epoch < max(1, self.epoch)
                    or sequence != self.sequence + 1 or flags & ~1):
                raise AppError("DATA_PROTOCOL", "invalid binary frame header")
            self.sequence = sequence
            self.epoch = epoch
            metadata = json.loads(await asyncio.wait_for(self.reader.readexactly(metadata_size), 2))
            if (not isinstance(metadata, dict) or metadata.get("stream_id") != identity.hex()
                    or metadata.get("stream_epoch") != epoch or metadata.get("delivery_sequence") != sequence):
                raise AppError("DATA_PROTOCOL", "frame metadata identity mismatch")
            payload = await asyncio.wait_for(self.reader.readexactly(payload_size), 2)
            if self.method == "data.subscribe":
                if payload_size:
                    raise AppError("DATA_PROTOCOL", "state data cannot contain media payload")
                return Sample(_record(metadata.pop("value")), _record(metadata))
            metadata.pop("value", None)
            self._observe(metadata, _HEADER.size + metadata_size + len(payload))
            return Frame(metadata, payload)
        except asyncio.CancelledError:
            await self.close()
            raise
        except (OSError, ValueError, RecursionError, asyncio.IncompleteReadError, asyncio.TimeoutError) as error:
            # Read the retained terminal reason before explicit close changes the handle.
            reason = {}
            try:
                reason = await self.state()
            except AppError:
                pass
            await self.close()
            failure = reason.get("error") or {}
            raise AppError(failure.get("code", "SOURCE_UNAVAILABLE"),
                           "receive session ended: " + reason.get("state", "connection_lost"),
                           retryable=failure.get("retryable", True),
                           **{key: failure.get(key) for key in ("scope", "recovery", "stream_id", "capability", "run_id")}) from error
        except AppError:
            await self.close()
            raise

    async def state(self):
        if self.handle is None:
            return {"state": "not_open"}
        return await self.robot.call("streams.state", {"stream_id": self.handle["stream_id"]}, CallContext.new(), timeout=5)

    async def events(self):
        """Bounded lifecycle events over the control lane, independent of frame reads."""
        if self.method == "data.subscribe":
            while True:
                if self._events:
                    yield self._events.popleft()
                    continue
                if self._failure:
                    raise self._failure
                if self._closed or self._ended:
                    return
                self._event_changed.clear()
                await self._event_changed.wait()
        after = 0
        while self.handle is not None:
            result = await self.robot.call("streams.events", {
                "stream_id": self.handle["stream_id"], "after_sequence": after},
                CallContext.new(), timeout=5)
            for event in result.get("events", []):
                event = _record(event)
                event["gap"] = event.sequence != after + 1
                after = event.sequence
                yield event
            if result.get("error") or result.get("state") in ("closed", "client_closed"):
                return
            await asyncio.sleep(0.1)

    async def close(self):
        if self._close_task is None:
            self._closed = True
            self._samples.clear()
            self._sample_changed.set()
            self._event_changed.set()
            self._close_task = asyncio.create_task(self._finish_close())
        # Cancelling a caller must not abandon the Broker's subscription.
        await asyncio.shield(self._close_task)

    async def _finish_close(self):
        if self._telemetry_task is not None:
            self._telemetry_task.cancel()
            await asyncio.gather(self._telemetry_task, return_exceptions=True)
            self._telemetry_task = None
        if self._channel is not None:
            await self._channel.detach(self)
            self._channel = None
        writer, self.writer = self.writer, None
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except (ConnectionError, OSError):
                pass
        if self.handle is not None:
            try:
                await self.robot.call("streams.close", {"stream_id": self.handle["stream_id"]}, CallContext.new(), timeout=5)
            except AppError:
                # The idempotent Broker close can be retried without reopening
                # local delivery. Run exit also revokes any remaining handles.
                self._close_task = None

    async def __aexit__(self, *_):
        await self.close()


class DeviceData:
    def __init__(self, robot):
        self.robot = robot

    async def diagnostics(self, ctx):
        return await self.robot.call("data.diagnostics", {}, ctx, timeout=5)

    async def discover(self, ctx):
        return await self.robot.call("data.discover", {}, ctx)

    async def describe(self, capability, ctx):
        return await self.robot.call("data.describe", {"capability": capability}, ctx)

    async def get(self, capability, ctx, *, max_age_ms=2000, timeout_ms=2000):
        result = await self.robot.call("data.get", {"capability": capability, "max_age_ms": max_age_ms,
                                                   "timeout_ms": timeout_ms}, ctx, timeout=timeout_ms / 1000 + 1)
        return Sample(_record(result["value"]), _record(result["metadata"]))

    async def query(self, capability, arguments, ctx, *, timeout_ms=2000):
        return await self.robot.call("data.query", {"capability": capability, "arguments": arguments,
                                                   "timeout_ms": timeout_ms}, ctx, timeout=timeout_ms / 1000 + 1)

    def subscribe(self, capability, ctx, *, max_hz=None, max_age_ms=2000, delivery=None,
                  transport="uds-events-v1"):
        return ReceiveSession(self.robot, "data.subscribe", capability, ctx, max_hz=max_hz,
                              max_age_ms=max_age_ms, delivery=delivery, transport=transport)


class Streams:
    def __init__(self, robot):
        self.robot = robot

    def open(self, capability, ctx, *, profile=None, transport="uds-binary-v1", max_hz=None):
        return ReceiveSession(self.robot, "streams.open", capability, ctx, profile=profile,
                              transport=transport, max_hz=max_hz)
