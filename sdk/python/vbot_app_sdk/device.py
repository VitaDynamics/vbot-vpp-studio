"""Typed device interfaces over the shared run dispatcher and binary channels."""
from __future__ import annotations

import asyncio
import math
import time
import weakref
from dataclasses import dataclass, replace
from typing import Callable, Generic, TypeVar

from . import models as m
from .data import ReceiveSession
from .runtime import AppError, CallContext

T = TypeVar("T")


def _project(convert, value):
    try:
        return convert(value)
    except (ValueError, TypeError, KeyError) as error:
        raise AppError("DATA_PROTOCOL", "invalid typed device result") from error


def _camera(value):
    try:
        return m.Camera(value)
    except (ValueError, TypeError) as error:
        raise AppError("BAD_REQUEST", "camera must be left or right") from error


def _positive(value, maximum, name):
    if type(value) is not int or not 0 < value <= maximum:
        raise AppError("BAD_REQUEST", f"{name} must be an integer in 1..{maximum}")


def _sample(model, sample):
    return m.Sample(m.decode(model, sample.value), m.decode(m.SampleMetadata, sample.metadata))


def _component(model, value):
    return m.Component(m.decode(str, value["status"]), m.decode(model | None, value["value"]),
                       m.decode(m.SampleMetadata | None, value["metadata"]))


def _motion(sample):
    v = sample.value
    return m.Sample(m.MotionState(_component(m.PostureState, v["posture"]),
                                  _component(m.BodyActionStatus, v["body"]),
                                  _component(m.HeadStatus, v["head"])),
                    m.decode(m.SampleMetadata, sample.metadata))


def _remote(sample):
    v = sample.value
    return m.Sample(m.RemoteState(_component(m.RemoteConnection, v["connection"]),
                                  _component(m.Ranging, v["ranging"])),
                    m.decode(m.SampleMetadata, sample.metadata))


class TypedSession(Generic[T]):
    """Owns the underlying receive handle; cancellation closes this handle only."""
    def __init__(self, session: ReceiveSession, convert: Callable):
        self._session, self._convert = session, convert

    async def __aenter__(self):
        await self._session.__aenter__()
        return self

    async def __aexit__(self, *args):
        await self._session.__aexit__(*args)

    def __aiter__(self):
        return self

    async def __anext__(self) -> T:
        try:
            return _project(self._convert, await self._session.__anext__())
        except AppError:
            await self._session.close()
            raise
        except (ValueError, TypeError, KeyError) as error:
            await self._session.close()
            raise AppError("DATA_PROTOCOL", "invalid typed device result") from error

    async def close(self):
        await self._session.close()

    async def state(self):
        return await self._session.state()

    def events(self):
        return self._session.events()


class StateReader(Generic[T]):
    def __init__(self, robot, capability, model, convert=None):
        self._robot, self._capability, self._model = robot, capability, model
        self._convert = convert or (lambda sample: _sample(model, sample))

    async def get(self, ctx: CallContext, *, max_age_ms: int = 2000,
                  timeout_ms: int = 2000) -> m.Sample[T]:
        _positive(max_age_ms, 60000, "max_age_ms")
        _positive(timeout_ms, 5000, "timeout_ms")
        return _project(self._convert, await self._robot.data.get(
            self._capability, ctx, max_age_ms=max_age_ms, timeout_ms=timeout_ms))

    def watch(self, ctx: CallContext, *, max_hz: float | None = None,
              max_age_ms: int = 2000) -> TypedSession[m.Sample[T]]:
        _positive(max_age_ms, 60000, "max_age_ms")
        if max_hz is not None and (type(max_hz) not in (int, float) or
                                   not math.isfinite(max_hz) or max_hz <= 0):
            raise AppError("BAD_REQUEST", "max_hz must be a positive finite number")
        return TypedSession(self._robot.data.subscribe(self._capability, ctx,
                            max_hz=max_hz, max_age_ms=max_age_ms), self._convert)


class EventReader(Generic[T]):
    def __init__(self, robot, capability, model, convert=None):
        self._robot, self._capability = robot, capability
        self._convert = convert or (lambda sample: _sample(model, sample))

    def events(self, ctx: CallContext) -> TypedSession[T]:
        return TypedSession(self._robot.data.subscribe(self._capability, ctx, delivery="fifo"), self._convert)


class Remote:
    def __init__(self, robot):
        self.state = StateReader[m.RemoteState](robot, "remote.state.v1", m.RemoteState, _remote)


class Input:
    def __init__(self, robot):
        self.touch = EventReader[m.Sample[m.TouchEvent]](robot, "input.touch.v1", m.TouchEvent)
        self.buttons = EventReader[m.Sample[m.ButtonEvent]](robot, "input.buttons.v1", m.ButtonEvent)


class Vision:
    def __init__(self, robot):
        self._robot = robot
        self.detections = StateReader[m.Detections2D](robot, "perception.detections2d.v1", m.Detections2D)
        self.poses = EventReader[m.Sample[m.PoseEvent]](robot, "perception.poses.v1", m.PoseEvent)

    def open_bev_map(self, ctx: CallContext, *, max_hz: float | None = None) -> TypedSession[m.BevMapFrame]:
        if max_hz is not None and (type(max_hz) not in (int, float) or
                                   not math.isfinite(max_hz) or max_hz <= 0):
            raise AppError("BAD_REQUEST", "max_hz must be a positive finite number")
        return TypedSession(self._robot.streams.open("perception.bev_map.v1", ctx, max_hz=max_hz), m.BevMapFrame)

    def open_depth(self, ctx: CallContext, *, max_hz: float | None = None) -> TypedSession[m.DepthFrame]:
        if max_hz is not None and (type(max_hz) not in (int, float) or
                                   not math.isfinite(max_hz) or max_hz <= 0):
            raise AppError("BAD_REQUEST", "max_hz must be a positive finite number")
        return TypedSession(self._robot.streams.open("perception.depth.v1", ctx, max_hz=max_hz), m.DepthFrame)


def _speech(sample):
    kind, value = sample.value["kind"], sample.value["event"]
    if kind == "capture":
        event = m.decode(m.CaptureEvent, {"phase": value["payload_type"],
                         "event_time_ns": value.get("event_time_ns"), **value["payload"]})
    elif kind == "wakeup":
        event = m.decode(m.WakeupInfo, value)
    elif kind == "agent_asr":
        if value.get("payload_type") != "AsrEvent":
            raise AppError("DATA_PROTOCOL", "unexpected ASR observation variant")
        event = m.decode(m.RecognizedSpeech, {**value["payload"],
                         "user_interaction_context": value.get("user_interaction_context")})
    else:
        raise AppError("DATA_PROTOCOL", "unknown speech event kind")
    return m.SpeechEvent(kind, event, m.decode(m.SampleMetadata, sample.metadata))


class Speech(EventReader[m.SpeechEvent]):
    def __init__(self, robot):
        super().__init__(robot, "speech.events.v1", m.SpeechEvent, _speech)


class Calibration:
    def __init__(self, robot):
        self._robot = robot

    async def get(self, ctx: CallContext, *, camera: m.Camera = m.Camera.LEFT,
                  max_age_ms: int = 2000, timeout_ms: int = 2000) -> m.Sample[m.CameraCalibration]:
        camera = _camera(camera)
        _positive(max_age_ms, 60000, "max_age_ms")
        _positive(timeout_ms, 5000, "timeout_ms")
        sample = await self._robot.data.get(f"camera.{camera.value}.calibration.v1", ctx,
                                           max_age_ms=max_age_ms, timeout_ms=timeout_ms)
        return _project(lambda value: _sample(m.CameraCalibration, value), sample)


class _JpegGate:
    next_at = 0.0


_JPEG_GATES = weakref.WeakValueDictionary()


def _jpeg(frame):
    v = frame.metadata
    width, height = m.decode(int, v["width"]), m.decode(int, v["height"])
    if not width or not height or width < 0 or height < 0:
        raise AppError("DATA_PROTOCOL", "invalid JPEG dimensions")
    return m.JpegImage(frame.copy(), m.Camera(v["camera"]), width, height,
                       m.decode(int | None, v.get("capture_timestamp_ns")),
                       m.decode(m.SampleMetadata, v))


class Camera:
    def __init__(self, robot):
        self._robot = robot
        self.calibration = Calibration(robot)
        self._gate = None

    async def capture_jpeg(self, ctx: CallContext, *, camera: m.Camera = m.Camera.LEFT,
                           width: int = 1280, height: int = 720, quality: int = 85,
                           timeout_ms: int = 2000) -> m.JpegImage:
        camera = _camera(camera)
        for value, maximum, name in ((width, 4096, "width"), (height, 4096, "height"),
                                      (quality, 100, "quality"), (timeout_ms, 5000, "timeout_ms")):
            _positive(value, maximum, name)
        # All Robot objects using this runtime share the SDK precheck; the
        # Manager remains authoritative across processes/runtime objects.
        now = time.monotonic()
        if self._gate is None:
            key = (str(self._robot.runtime.data_socket), self._robot.runtime.run_id)
            self._gate = _JPEG_GATES.get(key)
            if self._gate is None:
                self._gate = _JPEG_GATES[key] = _JpegGate()
        remaining = self._gate.next_at - now
        if remaining > 0:
            raise AppError("RATE_LIMITED", "JPEG requests require a one-second interval per run",
                           retryable=True, scope="run", retry_after_ms=int(remaining * 1000) + 1)
        reservation = now + 1
        self._gate.next_at = reservation
        arguments = {"camera": camera.value, "width": width, "height": height, "quality": quality}
        session = ReceiveSession(self._robot, "streams.capture", "camera.jpeg.v1", ctx,
                                 arguments=arguments, timeout_ms=timeout_ms)
        try:
            async with session:
                async with await session.__anext__() as frame:
                    return _project(_jpeg, frame)
        except AppError as error:
            # An explicit admission refusal did not consume the host interval.
            # The same code after a handle was issued can be a delivery error.
            if (session.handle is None and self._gate.next_at == reservation
                    and error.code in {"RESOURCE_EXHAUSTED", "CAPABILITY_NOT_DECLARED",
                                       "BAD_REQUEST", "UNSUPPORTED_PROFILE", "INVALID_OPERATION",
                                       "INVOCATION_EXPIRED", "RUN_REVOKED"}):
                self._gate.next_at = 0.0
            raise

    def open_video(self, ctx: CallContext, *, camera: m.Camera = m.Camera.LEFT,
                   profile: str = "full") -> ReceiveSession:
        camera = _camera(camera)
        if profile not in ("full", "half", "quarter"):
            raise AppError("UNSUPPORTED_PROFILE", "unknown video source profile")
        suffix = "" if profile == "full" else "." + profile
        return self._robot.streams.open(f"camera.{camera.value}.video.h265{suffix}.v1", ctx, profile=profile)


class Microphone:
    def __init__(self, robot):
        self._robot = robot

    def open(self, ctx: CallContext) -> TypedSession[m.AudioFrame]:
        return TypedSession(self._robot.streams.open("audio.microphone.v1", ctx), m.AudioFrame)


def _utterance(frame):
    v = frame.metadata
    try:
        size = len(frame.payload)
        if (not size or size % 131 or
                size // 131 * 256 * 1000 > m.REMOTE_AUDIO_MAX_DURATION_MS * 16000):
            raise AppError("DATA_PROTOCOL", "remote audio exceeds 30 seconds or has incomplete ADPCM frames")
        return m.RemoteUtterance(frame.copy(), m.decode(str, v["utterance_id"]),
                                 m.decode(str, v["source_interaction_id"]),
                                 m.decode(m.AudioFormat, v), m.decode(m.SampleMetadata, v),
                                 m.decode(int, v["observation_started_monotonic_ns"]),
                                 m.decode(int | None, v.get("released_received_monotonic_ns")),
                                 m.decode(str, v["end_reason"]), m.decode(str, v["integrity"]),
                                 m.decode(bool, v["start_unknown"]), m.decode(bool, v["truncated"]),
                                 m.decode(bool, v["detected_gap"]),
                                 m.decode(m.SampleMetadata | None, v.get("last_segment_metadata")),
                                 m.decode(m.SampleMetadata | None, v.get("release_metadata")),
                                 m.decode(int | None, v.get("first_audio_received_monotonic_ns")))
    finally:
        frame.payload.release()


class RemoteAudio:
    MAX_DURATION_MS = m.REMOTE_AUDIO_MAX_DURATION_MS

    def __init__(self, robot):
        self._robot = robot

    def utterances(self, ctx: CallContext) -> TypedSession[m.RemoteUtterance]:
        """Receive ADPCM rounds of at most MAX_DURATION_MS encoded audio.

        The host discards an entire round when it exceeds 30 seconds, including
        any buffered prefix. No truncated recording is yielded for that round.
        Observe events() for reason='audio_duration_exceeded'; reception remains
        open for subsequent rounds. The limit counts 256 samples per 131-byte
        frame at 16000 Hz, not arrival elapsed time or Topic message count.
        Capacity rejection also discards the whole round. Unassociated input
        ends active recordings with association_error, truncated=True and
        detected_gap=True; inspect end_reason before using a returned recording.
        """
        return TypedSession(self._robot.streams.open("audio.remote.utterances.v1", ctx), _utterance)


class Audio:
    def __init__(self, robot):
        self._robot = robot
        self.microphone = Microphone(robot)
        self.remote = RemoteAudio(robot)


    async def set_file_volume(self, percent: int) -> int:
        """Set this run's file playback gain, including future files. Return the applied percent."""
        if type(percent) is not int or not 0 <= percent <= 100:
            raise AppError("INVALID_VOLUME", "file volume must be an integer from 0 to 100")
        params = {"percent": percent, "issued_ns": time.monotonic_ns()}
        ctx = CallContext.new()
        try:
            result = await self._robot.call("audio.file.set_volume", params, ctx, timeout=5)
        except AppError as error:
            # Older volume-capable hosts reject extra fields before applying gain.
            if error.code != "BAD_REQUEST" or str(error) != "unsupported field: issued_ns":
                raise
            result = await self._robot.call("audio.file.set_volume", {"percent": percent}, ctx, timeout=5)
        return result["percent"]

    async def play_file(self, source, *, playback_id=None):
        """Prepare and play an App path or UsbFileRef (up to 600 seconds)."""
        from .media_files import play_file
        return await play_file(self._robot, source, playback_id=playback_id)


class MotorFirmware:
    def __init__(self, robot):
        self._robot = robot

    async def get(self, ctx: CallContext, *, ids: tuple[int, ...] = (),
                  timeout_ms: int = 2000) -> m.MotorFirmwareVersions:
        _positive(timeout_ms, 5000, "timeout_ms")
        if (not isinstance(ids, (list, tuple)) or len(ids) > 32 or
                any(type(v) is not int or not 0 <= v <= 65535 for v in ids)):
            raise AppError("BAD_REQUEST", "ids must contain at most 32 unsigned 16-bit device IDs")
        result = await self._robot.data.query("system.firmware_version.motor.v1", {"ids": list(ids)}, ctx,
                                              timeout_ms=timeout_ms)
        return _project(lambda value: m.decode(m.MotorFirmwareVersions, value), result)


class System:
    def __init__(self, robot):
        self._robot = robot
        self.motor_firmware = MotorFirmware(robot)

    @staticmethod
    def _power_saving(sample) -> bool:
        value = sample.value
        if not isinstance(value, dict) or type(value.get("in_power_saving")) is not bool:
            raise AppError("DATA_PROTOCOL", "invalid power saving state")
        return value["in_power_saving"]

    def watch_power_saving(self) -> TypedSession[bool]:
        """Receive each valid state, including repeated heartbeats and changes."""
        return TypedSession(self._robot.data.subscribe(
            "system.power_state.v1", CallContext.new()), self._power_saving)

    async def set_power_saving(self, enabled: bool) -> None:
        """Request entry or exit once. Acceptance does not confirm completion."""
        if type(enabled) is not bool:
            raise AppError("BAD_REQUEST", "enabled must be a boolean")
        try:
            await self._robot.call("system.set_power_saving", {"enabled": enabled},
                                   CallContext.new(), timeout=3)
        except AppError as error:
            # A lost reply may follow an accepted switch.
            if error.code == "BROKER_UNAVAILABLE":
                error.retryable = False
            raise


@dataclass(frozen=True)
class SnapshotItem(Generic[T]):
    sample: m.Sample[T] | None
    error: AppError | None


@dataclass(frozen=True)
class StatusSnapshot:
    battery: SnapshotItem[m.BatteryState]
    odometry: SnapshotItem[m.Odometry]
    motion: SnapshotItem[m.MotionState]


class Status:
    def __init__(self, robot):
        self._robot = robot

    async def snapshot(self, ctx: CallContext, *, max_age_ms: int = 2000,
                       timeout_ms: int = 2000) -> StatusSnapshot:
        _positive(max_age_ms, 60000, "max_age_ms")
        _positive(timeout_ms, 5000, "timeout_ms")
        async def get(reader):
            try:
                child = replace(ctx, invocation_id=CallContext.new().invocation_id)
                return SnapshotItem(await reader.get(child, max_age_ms=max_age_ms,
                                                       timeout_ms=timeout_ms), None)
            except AppError as error:
                return SnapshotItem(None, error)
        return StatusSnapshot(*await asyncio.gather(get(self._robot.battery),
                              get(self._robot.odometry), get(self._robot.motion.state)))


def attach(robot):
    robot.battery = StateReader[m.BatteryState](robot, "sensor.bms_state.v1", m.BatteryState)
    robot.odometry = StateReader[m.Odometry](robot, "navigation.odometry.v1", m.Odometry)
    robot.motion.state = StateReader[m.MotionState](robot, "motion.state.v1", m.MotionState, _motion)
    robot.remote, robot.input = Remote(robot), Input(robot)
    robot.location = StateReader[m.Location](robot, "location.geographic.v1", m.Location)
    robot.camera, robot.vision = Camera(robot), Vision(robot)
    robot.speech, robot.audio = Speech(robot), Audio(robot)
    robot.system, robot.status = System(robot), Status(robot)
