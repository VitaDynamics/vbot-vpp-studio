"""Typed read-only device values. Units and provenance are retained from sources.

Missing optional fields remain None. A received/default wire scalar is not a health
assertion. Coordinates, source time and receipt age must be interpreted separately.
"""
from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from typing import Generic, TypeVar, get_args, get_origin, get_type_hints
from types import UnionType
from functools import lru_cache

from .runtime import AppError

T = TypeVar("T")

@dataclass(frozen=True)
class Version3:
    v0: int | None = None
    v1: int | None = None
    v2: int | None = None


@dataclass(frozen=True)
class Version3Ushort:
    v0: int | None = None
    v1: int | None = None
    v2: int | None = None


@dataclass(frozen=True)
class TempArray16:
    values: tuple[float, ...] | None = None


@dataclass(frozen=True)
class VoltageArray16:
    values: tuple[int, ...] | None = None


class ChargeState(str, Enum):
    UNKNOWN = "UNKNOWN"
    IDLE = "IDLE"
    CHARGING = "CHARGING"
    FULL = "FULL"


class ChargeSource(str, Enum):
    NONE = "NONE"
    PD = "PD"
    DOCK = "DOCK"
    UNKNOWN = "UNKNOWN"


class PdRole(str, Enum):
    UNKNOWN = "UNKNOWN"
    SINK = "SINK"
    SOURCE = "SOURCE"


@dataclass(frozen=True)
class BatteryState:
    sensor_timestamp_ns: int | None = None
    request_shutdown: bool | None = None
    protocol_version: Version3 | None = None
    vendor: str | None = None
    hw_version: Version3 | None = None
    sw_version: Version3 | None = None
    last_alarm: int | None = None
    nominal_capacity_mah: int | None = None
    count_ntc_cell: int | None = None
    count_ntc_mos: int | None = None
    count_serial: int | None = None
    manufacturer_year: int | None = None
    manufacturer_month: int | None = None
    manufacturer_day: int | None = None
    serial_number: str | None = None
    voltage_mv: int | None = None
    current_ma: int | None = None
    soc_percent: float | None = None
    soh_percent: float | None = None
    remaining_capacity_mah: int | None = None
    mos_charge_is_open: int | None = None
    mos_discharge_is_open: int | None = None
    mos_xt30_is_open: int | None = None
    mos_pre_discharge_is_open: int | None = None
    alarm: int | None = None
    vendor_alarm: int | None = None
    temperatures_c: TempArray16 | None = None
    voltages_single_mv: VoltageArray16 | None = None
    cycles: int | None = None
    full_charge_capacity_mah: int | None = None
    charging_voltage_xt30_charger_mv: int | None = None
    charging_voltage_xt30_bus_mv: int | None = None
    equilibrium_state: int | None = None
    is_charger_connected: bool | None = None
    charge_state: ChargeState | None = None
    button_press_count: int | None = None
    button_press_count_valid: bool | None = None
    charge_source: ChargeSource | None = None
    pd_role: PdRole | None = None
    alarm_full: int | None = None
    p_positive_voltage_mv: int | None = None
    recharge_thresh_percent: float | None = None
    record_counts_start: int | None = None
    record_counts_end: int | None = None
    smart_charge_soc_limit: int | None = None
    smart_charge_enabled: bool | None = None


@dataclass(frozen=True)
class Point3D:
    x: float | None = None
    y: float | None = None
    z: float | None = None


@dataclass(frozen=True)
class Quaternion:
    x: float | None = None
    y: float | None = None
    z: float | None = None
    w: float | None = None


@dataclass(frozen=True)
class OdometryTwist:
    linear: Point3D | None = None
    angular: Point3D | None = None


@dataclass(frozen=True)
class Covariance36:
    values: tuple[float, ...] | None = None


@dataclass(frozen=True)
class Odometry:
    sensor_timestamp_ns: int | None = None
    frame_id: str | None = None
    child_frame_id: str | None = None
    pose_position: Point3D | None = None
    pose_orientation: Quaternion | None = None
    twist: OdometryTwist | None = None
    pose_covariance: Covariance36 | None = None
    twist_covariance: Covariance36 | None = None
    body_position_in_map: Point3D | None = None
    body_orientation_in_map: Quaternion | None = None
    head_position_in_body: Point3D | None = None
    head_orientation_in_body: Quaternion | None = None


class Posture(str, Enum):
    UNKNOWN = "UNKNOWN"
    STANDING = "STANDING"
    LYING = "LYING"
    TRANSITIONING = "TRANSITIONING"


class Motion(str, Enum):
    IDLE = "IDLE"
    RECOVERING = "RECOVERING"
    EMERGENCY = "EMERGENCY"


@dataclass(frozen=True)
class PostureState:
    heartbeat_seq: int | None = None
    posture: Posture | None = None
    motion: Motion | None = None
    current_action: str | None = None
    source: str | None = None
    stamp_ns: int | None = None


class BodyActionExecStatus(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"


class BodyActionMode(str, Enum):
    PASSIVE = "PASSIVE"
    FIXED_STAND = "FIXED_STAND"
    FIXED_LAYDOWN = "FIXED_LAYDOWN"
    SAFE_STOP_SEQUENCE = "SAFE_STOP_SEQUENCE"
    SAFE_LAYDOWN_SEQUENCE = "SAFE_LAYDOWN_SEQUENCE"
    RL = "RL"
    RL_TROT = "RL_TROT"
    MPC = "MPC"
    STREAM = "STREAM"
    RL_PILOT = "RL_PILOT"
    RL_RECOVERY = "RL_RECOVERY"
    LAYDOWN = "LAYDOWN"
    EXTERNAL = "EXTERNAL"
    OPENTRACK = "OPENTRACK"
    RECOVERY_ACTION = "RECOVERY_ACTION"
    DAMPER = "DAMPER"
    RL_ACTION_POLICY1 = "RL_ACTION_POLICY1"
    RL_ACTION_POLICY2 = "RL_ACTION_POLICY2"
    RL_ACTION_POLICY3 = "RL_ACTION_POLICY3"
    HIMLOCO_ACTION = "HIMLOCO_ACTION"


@dataclass(frozen=True)
class BodyActionStatus:
    status: BodyActionExecStatus | None = None
    mode: BodyActionMode | None = None
    mode_str: str | None = None
    modify_source: str | None = None


@dataclass(frozen=True)
class HeadStatus:
    state: int | None = None
    current_action: str | None = None
    pending_action: str | None = None
    fault_reason: str | None = None


class UwbConnectionState(str, Enum):
    IDLE = "IDLE"
    CONNECTED = "CONNECTED"
    RANGING = "RANGING"


class UwbMode(str, Enum):
    BLE = "BLE"
    ANCHOR = "ANCHOR"


@dataclass(frozen=True)
class RemoteConnection:
    state: UwbConnectionState | None = None
    mode: UwbMode | None = None
    battery_percentage: int | None = None
    preamble_code: int | None = None
    tag_mac_addr: tuple[int, ...] | None = None
    rssi_dbm: int | None = None
    angle_offset: float | None = None
    is_charging: bool | None = None


@dataclass(frozen=True)
class Ranging:
    """Distance/filtered distance: m; angle/pitch/filtered angle: degrees.

    RSSI is dBm per antenna; pos_confidence is a device score in 0..100,
    not a calibrated probability. Direction axes follow the UWB source;
    no robot/map coordinate transform is implied. Zero is not a validity flag.
    """
    sync_cnt: int | None = None
    distance: float | None = None
    angle: float | None = None
    pitch: float | None = None
    rssi: tuple[int, ...] | None = None
    pos_confidence: int | None = None
    distance_filtered: float | None = None
    angle_filtered: float | None = None


@dataclass(frozen=True)
class TouchEvent:
    total_count: int | None = None
    since_boot_count: int | None = None


class TagInteractionCommand(str, Enum):
    Unknown = "Unknown"
    DoubleClickOn = "DoubleClickOn"
    DoubleClickOff = "DoubleClickOff"
    TripleClick = "TripleClick"
    SingleClick = "SingleClick"


@dataclass(frozen=True)
class ButtonEvent:
    command: TagInteractionCommand | None = None


class GnssFusionSource(str, Enum):
    NONE = "NONE"
    GNSS = "GNSS"
    CELL = "CELL"
    CACHE = "CACHE"
    WIFI = "WIFI"
    MAP_ANCHOR = "MAP_ANCHOR"


class GnssFusionState(str, Enum):
    NO_GLOBAL = "NO_GLOBAL"
    NETWORK_BOOTSTRAP = "NETWORK_BOOTSTRAP"
    DIRECT_GNSS = "DIRECT_GNSS"
    GNSS_ANCHORED = "GNSS_ANCHORED"
    MAP_ANCHORED = "MAP_ANCHORED"
    COASTING = "COASTING"
    FALLBACK = "FALLBACK"
    CACHE_FALLBACK = "CACHE_FALLBACK"
    GNSS_TRANSLATION_ALIGNED = "GNSS_TRANSLATION_ALIGNED"


class GnssFixStatus(str, Enum):
    NO_FIX = "NO_FIX"
    FIX = "FIX"
    SBAS_FIX = "SBAS_FIX"
    GBAS_FIX = "GBAS_FIX"


class GnssService(str, Enum):
    NONE = "NONE"
    GPS = "GPS"
    GLONASS = "GLONASS"
    COMPASS = "COMPASS"
    GALILEO = "GALILEO"


class GnssCovarianceType(str, Enum):
    UNKNOWN = "UNKNOWN"
    APPROXIMATED = "APPROXIMATED"
    DIAGONAL_KNOWN = "DIAGONAL_KNOWN"
    KNOWN = "KNOWN"


class GnssNetworkInput(str, Enum):
    NONE = "NONE"
    WIFI_APS = "WIFI_APS"
    SERVING_CELL = "SERVING_CELL"
    NEIGHBOR_CELLS = "NEIGHBOR_CELLS"
    HISTORY_CELLS = "HISTORY_CELLS"
    IP_ONLY = "IP_ONLY"


class GnssCacheSaveReason(str, Enum):
    UNKNOWN = "UNKNOWN"
    GRACEFUL_SHUTDOWN = "GRACEFUL_SHUTDOWN"
    MOTION_STOPPED = "MOTION_STOPPED"
    PERIODIC_MOVING = "PERIODIC_MOVING"
    LEGACY = "LEGACY"


class GnssYawAlignmentState(str, Enum):
    UNOBSERVED = "UNOBSERVED"
    CANDIDATE = "CANDIDATE"
    CONFIRMED_SESSION = "CONFIRMED_SESSION"
    PRECISE_SESSION = "PRECISE_SESSION"
    MAP_ANCHORED = "MAP_ANCHORED"
    DEGRADED = "DEGRADED"


class GnssYawAlignmentSource(str, Enum):
    NONE = "NONE"
    GNSS_TRAJECTORY = "GNSS_TRAJECTORY"
    MAP_ANCHOR = "MAP_ANCHOR"
    NETWORK_TRAJECTORY = "NETWORK_TRAJECTORY"


class GnssYawAlignmentRejectReason(str, Enum):
    NONE = "NONE"
    INSUFFICIENT_SAMPLES = "INSUFFICIENT_SAMPLES"
    INSUFFICIENT_DURATION = "INSUFFICIENT_DURATION"
    SHORT_BASELINE = "SHORT_BASELINE"
    FIT_FAILED = "FIT_FAILED"
    HIGH_RESIDUAL = "HIGH_RESIDUAL"
    TRANSLATION_UNCERTAIN = "TRANSLATION_UNCERTAIN"
    INSUFFICIENT_BLOCKS = "INSUFFICIENT_BLOCKS"
    INSUFFICIENT_LONG_BASELINES = "INSUFFICIENT_LONG_BASELINES"
    LONG_BASELINE_INCONSISTENT = "LONG_BASELINE_INCONSISTENT"
    BLOCK_UNSTABLE = "BLOCK_UNSTABLE"
    YAW_UNCERTAIN = "YAW_UNCERTAIN"


@dataclass(frozen=True)
class Location:
    sensor_timestamp_ns: int | None = None
    source: GnssFusionSource | None = None
    valid: bool | None = None
    latitude: float | None = None
    longitude: float | None = None
    altitude: float | None = None
    fix_status: GnssFixStatus | None = None
    service: GnssService | None = None
    accuracy_m: float | None = None
    position_covariance: tuple[float, ...] | None = None
    position_covariance_type: GnssCovarianceType | None = None
    fusion_state: GnssFusionState | None = None
    publish_timestamp_ns: int | None = None
    source_timestamp_ns: int | None = None
    source_age_ms: int | None = None
    used_wifi: bool | None = None
    propagated_by_slam: bool | None = None
    anchor_sample_count: int | None = None
    anchor_robust_rms_m: float | None = None
    network_input_mask: int | None = None
    wifi_ap_count: int | None = None
    serving_cell_count: int | None = None
    neighbor_cell_count: int | None = None
    history_cell_count: int | None = None
    network_provenance_complete: bool | None = None
    cached_original_source: GnssFusionSource | None = None
    cache_save_reason: GnssCacheSaveReason | None = None
    absolute_source_timestamp_ns: int | None = None
    correction_source: GnssFusionSource | None = None
    yaw_alignment_state: GnssYawAlignmentState | None = None
    yaw_alignment_source: GnssYawAlignmentSource | None = None
    map_to_enu_yaw_rad: float | None = None
    yaw_stddev_deg: float | None = None
    yaw_baseline_m: float | None = None
    yaw_effective_block_count: int | None = None
    yaw_robust_rms_m: float | None = None
    yaw_long_baseline_p90_deg: float | None = None
    yaw_alignment_reject_reason: GnssYawAlignmentRejectReason | None = None
    yaw_candidate_rad: float | None = None
    yaw_pair_consensus_rad: float | None = None
    yaw_fit_pair_delta_deg: float | None = None
    yaw_block_dispersion_deg: float | None = None
    yaw_sample_count: int | None = None
    yaw_long_baseline_pair_count: int | None = None


@dataclass(frozen=True)
class BBox2D:
    center_x: float | None = None
    center_y: float | None = None
    width: float | None = None
    height: float | None = None


@dataclass(frozen=True)
class Detection2D:
    bbox: BBox2D | None = None
    class_id: str | None = None
    score: float | None = None


@dataclass(frozen=True)
class Detections2D:
    detections: tuple[Detection2D, ...] | None = None
    frame_width: int | None = None
    frame_height: int | None = None
    timestamp_ns: int | None = None
    frame_id: str | None = None


@dataclass(frozen=True)
class Keypoint2D:
    x: float | None = None
    y: float | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class PoseEvent:
    class_id: int | None = None
    score: float | None = None
    bbox_min: Point3D | None = None
    bbox_max: Point3D | None = None
    keypoints: tuple[Keypoint2D, ...] | None = None
    frame_id: str | None = None
    timestamp_ns: int | None = None


class WakeupInfoSource(str, Enum):
    DOG = "DOG"
    PHONE = "PHONE"


@dataclass(frozen=True)
class WakeupInfo:
    timestamp_ns: int | None = None
    wakeup_source: WakeupInfoSource | None = None
    doa_angle: int | None = None
    wakeup_word: str | None = None
    user_interaction_context: InteractionIdentity | None = None


@dataclass(frozen=True)
class Time:
    sec: int | None = None
    nsec: int | None = None


@dataclass(frozen=True)
class RegionOfInterest:
    x_offset: int | None = None
    y_offset: int | None = None
    height: int | None = None
    width: int | None = None
    do_rectify: bool | None = None


@dataclass(frozen=True)
class CameraCalibration:
    timestamp: Time | None = None
    frame_id: str | None = None
    width: int | None = None
    height: int | None = None
    distortion_model: str | None = None
    d: tuple[float, ...] | None = None
    k: tuple[float, ...] | None = None
    r: tuple[float, ...] | None = None
    p: tuple[float, ...] | None = None
    binning_x: int | None = None
    binning_y: int | None = None
    roi: RegionOfInterest | None = None


class Camera(str, Enum):
    LEFT = "left"
    RIGHT = "right"


@dataclass(frozen=True)
class InteractionIdentity:
    user_interaction_id: str | None = None
    source_event_type: str | int | None = None
    source_timestamp_ns: int | None = None


@dataclass(frozen=True)
class SampleMetadata:
    # Composite delivery identity is independent of each original publisher.
    origin: SampleMetadata | None = None
    composition_source_gap: bool | None = None
    capability: str | None = None
    source_epoch: str | None = None
    source_sequence: int | None = None
    source_schema_sha256: str | None = None
    source_timestamp_ns: int | None = None
    source_publish_timestamp_ns: int | None = None
    source_publish_clock: str | None = None
    timestamp: Time | None = None
    source_clock: str | None = None
    observation_timestamp_ns: int | None = None
    composition_input_dropped: int | None = None
    composition_input_gap: bool | None = None
    host_received_monotonic_ns: int | None = None
    validity: str | None = None
    frame_id: str | None = None
    stream_epoch: int | None = None
    delivery_sequence: int | None = None
    discontinuity: bool | None = None
    gap: bool | None = None
    dropped: int | None = None
    sdk_dropped: int | None = None
    user_interaction_context: InteractionIdentity | None = None


@dataclass(frozen=True)
class Sample(Generic[T]):
    value: T
    metadata: SampleMetadata


@dataclass(frozen=True)
class Component(Generic[T]):
    status: str
    value: T | None
    metadata: SampleMetadata | None


@dataclass(frozen=True)
class MotionState:
    posture: Component[PostureState]
    body: Component[BodyActionStatus]
    head: Component[HeadStatus]
    # The domain's IDLE enum does not assert zero velocity.
    moving: bool | None = None


@dataclass(frozen=True)
class RemoteState:
    connection: Component[RemoteConnection]
    ranging: Component[Ranging]


@dataclass(frozen=True)
class MotorVersion:
    device_type: str | None = None
    device_id: int | None = None
    name: str | None = None
    vendor: str | None = None
    sn: str | None = None
    sw_version: str | None = None
    hw_version: str | None = None
    protocol_version: str | None = None
    sdk_version: str | None = None
    build_meta: str | None = None
    commit: str | None = None
    extra_keys: tuple[str, ...] | None = None
    extra_values: tuple[str, ...] | None = None


@dataclass(frozen=True)
class MotorFirmwareVersions:
    success: bool
    service_success: bool
    status: str | int
    message: str | None = None
    versions: tuple[MotorVersion, ...] = ()


@dataclass(frozen=True)
class RecognizedSpeech:
    text: str | None = None
    provider: str | None = None
    is_final: bool | None = None
    admitted: bool | None = None
    confidence: float | None = None
    language: str | None = None
    is_reject: bool | None = None
    reject_reason: str | None = None
    mode_epoch: int | None = None
    user_interaction_context: InteractionIdentity | None = None


@dataclass(frozen=True)
class CaptureEvent:
    phase: str
    event_time_ns: int | None = None
    candidate_id: str | None = None
    subject_id: str | None = None
    source_key: str | None = None
    outcome: str | None = None
    reason_code: str | None = None


@dataclass(frozen=True)
class SpeechEvent:
    kind: str
    event: RecognizedSpeech | WakeupInfo | CaptureEvent
    metadata: SampleMetadata


@dataclass(frozen=True)
class JpegImage:
    """An owned immutable JPEG; no context lifetime is required."""
    payload: bytes
    camera: Camera
    width: int
    height: int
    capture_timestamp_ns: int | None
    metadata: SampleMetadata
    undistorted: bool = False


@dataclass(frozen=True)
class AudioFormat:
    codec: str
    sample_rate_hz: int
    channels: int
    channel_layout: tuple[str, ...] = ()
    source_reported_sample_rate_hz: int | None = None
    source_metadata_mismatch: bool = False


class AudioFrame:
    """A PCM frame view. Exit releases it; copy() explicitly retains bytes."""
    def __init__(self, frame):
        self._frame = frame
        self.payload: memoryview = frame.payload
        self.metadata: SampleMetadata = decode(SampleMetadata, frame.metadata)
        self.format: AudioFormat = decode(AudioFormat, frame.metadata)
        self.input_source: str = decode(str, frame.metadata["input_source"])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self._frame.__aexit__()

    def copy(self) -> bytes:
        return self._frame.copy()


class BevMapFrame:
    """A flattened 2D BEV occupancy/height grid frame in base_link coordinates."""
    def __init__(self, frame):
        self._frame = frame
        v = frame.metadata
        self.payload: memoryview = frame.payload
        self.metadata: SampleMetadata = decode(SampleMetadata, v)
        self.width: int = decode(int, v["width"])
        self.height: int = decode(int, v["height"])
        self.channels: int = decode(int, v["channels"])
        self.resolution_m: float = decode(float, v["resolution_m"])
        self.z_resolution_m: float = decode(float, v["z_resolution_m"])
        self.x_min_m: float = decode(float, v["x_min_m"])
        self.y_min_m: float = decode(float, v["y_min_m"])
        self.z_min_m: float = decode(float, v["z_min_m"])
        self.z_max_m: float = decode(float, v["z_max_m"])
        self.encoding: str = decode(str, v["encoding"])
        self.frame_id: str = decode(str, v["frame_id"])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self._frame.__aexit__()

    def copy(self) -> bytes:
        return self._frame.copy()


class DepthFrame:
    """A 16UC1 metric depth frame (millimeters, little-endian) with camera calibration."""
    def __init__(self, frame):
        self._frame = frame
        v = frame.metadata
        self.payload: memoryview = frame.payload
        self.metadata: SampleMetadata = decode(SampleMetadata, v)
        self.width: int = decode(int, v["width"])
        self.height: int = decode(int, v["height"])
        self.encoding: str = decode(str, v["encoding"])
        self.unit: str = decode(str, v["unit"])
        self.frame_id: str = decode(str, v.get("frame_id", ""))
        self.camera_calibration: dict | None = v.get("camera_calibration")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self._frame.__aexit__()

    def copy(self) -> bytes:
        return self._frame.copy()


@dataclass(frozen=True)
class RemoteUtterance:
    """Owned ADPCM bytes, at most 30 seconds; release does not prove completeness."""
    payload: bytes
    utterance_id: str
    source_interaction_id: str
    format: AudioFormat
    metadata: SampleMetadata
    observation_started_monotonic_ns: int
    released_received_monotonic_ns: int | None
    end_reason: str
    integrity: str
    start_unknown: bool
    truncated: bool
    detected_gap: bool
    last_segment_metadata: SampleMetadata | None = None
    release_metadata: SampleMetadata | None = None
    first_audio_received_monotonic_ns: int | None = None

    @property
    def duration_ms(self) -> int:
        """Duration of the received encoded samples, not host elapsed time."""
        return len(self.payload) // 131 * 256 * 1000 // 16000


REMOTE_AUDIO_MAX_DURATION_MS = 30_000


@lru_cache(maxsize=128)
def _types(cls):
    return get_type_hints(cls)


def decode(cls, value):
    """Internal wire projection; public entry points return named types."""
    origin, args = get_origin(cls), get_args(cls)
    if value is None:
        if origin is UnionType and type(None) in args:
            return None
        raise AppError("DATA_PROTOCOL", "null is not allowed for this field")
    if origin is UnionType:
        for candidate in args:
            if candidate is type(None):
                continue
            try:
                return decode(candidate, value)
            except (TypeError, ValueError, AppError):
                pass
        raise AppError("DATA_PROTOCOL", "unexpected field type")
    if origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise AppError("DATA_PROTOCOL", "expected an array")
        return tuple(decode(args[0], item) for item in value)
    if isinstance(cls, type) and issubclass(cls, Enum):
        return cls(value)
    if is_dataclass(cls):
        if not isinstance(value, dict):
            raise AppError("DATA_PROTOCOL", "expected a structured value")
        types = _types(cls)
        return cls(**{f.name: decode(types[f.name], value[f.name])
                      for f in fields(cls) if f.name in value})
    if cls in (str, int, bool, float):
        if type(value) is cls or cls is float and type(value) is int:
            return cls(value)
        raise AppError("DATA_PROTOCOL", "unexpected scalar type")
    raise AppError("DATA_PROTOCOL", "unregistered SDK value type")
