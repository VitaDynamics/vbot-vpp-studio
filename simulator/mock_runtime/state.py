"""Virtual robot state, default sensor payloads, and event/fault injection helpers."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hashlib
import json
import math
import os
from pathlib import Path
import struct
import time
from typing import Any, Callable
import uuid
import wave


# Minimal valid 1x1 JPEG (160 bytes) used as default camera capture payload
DEFAULT_JPEG = bytes.fromhex(
    "ffd8ffe000104a46494600010101004800480000ffdb004300030202030202030303030403030405"
    "0805050404050a070706080c0a0c0c0b0a0b0b0d0e12100d0e110e0b0b1016101113141515150c0f"
    "171816141812141514ffc0000b080001000101011100ffc400140001000000000000000000000000"
    "00000009ffc40014100100000000000000000000000000000000ffda0008010100003f00d2cf20ffd9"
)


def now_ns() -> int:
    return time.monotonic_ns()


def wall_ns() -> int:
    return time.time_ns()


class DataPace:
    """Fractional max_hz sampler mirroring the device host DataPace schedule.

    Allows samples up to min(period/4, 25 ms) ahead of schedule and resyncs
    after genuine idle gaps (> 0.6 * period) to prevent burst catch-ups.
    """

    def __init__(self) -> None:
        self.next_due: float = 0.0

    @staticmethod
    def period(max_hz: float) -> float:
        if not (max_hz > 0.0) or not math.isfinite(max_hz):
            return 0.0
        return min(1.0 / max_hz, 3.15576e9)

    def should_skip(self, max_hz: float, now: float) -> bool:
        if self.next_due == 0.0 or self.next_due <= now:
            return False
        p = self.period(max_hz)
        if p <= 0.0:
            return False
        slack = min(p / 4.0, 0.025)
        return (self.next_due - now) > slack

    def record(self, max_hz: float, now: float) -> None:
        p = self.period(max_hz)
        if p <= 0.0:
            return
        max_lag = 0.6 * p
        resync = self.next_due == 0.0 or (now > self.next_due and (now - self.next_due) > max_lag)
        base = now if resync else self.next_due
        self.next_due = base + p


@dataclass
class AuditLog:
    """Observable record of all SDK side effects during a simulation run."""
    ready_called: bool = False
    file_volume_percent: int = 100
    speeches: list[dict[str, Any]] = field(default_factory=list)
    operations: list[dict[str, Any]] = field(default_factory=list)
    cancelled_tasks: list[str] = field(default_factory=list)
    pcm_sessions: dict[str, dict[str, Any]] = field(default_factory=dict)
    file_playbacks: dict[str, dict[str, Any]] = field(default_factory=dict)
    screen_contents: dict[str, dict[str, Any]] = field(default_factory=dict)
    video_playbacks: dict[str, dict[str, Any]] = field(default_factory=dict)
    teleop_sessions: dict[str, dict[str, Any]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    timeline: list[dict[str, Any]] = field(default_factory=list)
    _listeners: list[Callable[[dict[str, Any]], None]] = field(default_factory=list, repr=False)

    def record_event(self, kind: str, summary: str, **detail: Any) -> dict[str, Any]:
        ev = {
            "seq": len(self.timeline) + 1,
            "ts_ns": wall_ns(),
            "kind": kind,
            "summary": summary,
            "detail": detail,
        }
        self.timeline.append(ev)
        if len(self.timeline) > 500:
            del self.timeline[:-500]
        for cb in list(self._listeners):
            try:
                cb(ev)
            except Exception:
                pass
        return ev

    def register_listener(self, cb: Callable[[dict[str, Any]], None]) -> None:
        self._listeners.append(cb)

    def unregister_listener(self, cb: Callable[[dict[str, Any]], None]) -> None:
        if cb in self._listeners:
            self._listeners.remove(cb)


class VirtualDeviceState:
    """Mutable virtual robot hardware & sensor state with subscriber notifications."""

    def __init__(self) -> None:
        self.display_available: bool = True
        self.display_transitions: list[str] = ["none", "crossfade", "fade_black", "slide"]
        self.ear_light_modes: list[str] = [
            "FIXEDCOLOR", "BREATHING", "GRADIENT", "FLASHING", "CIRCLEANDFLASH", "PULSE",
        ]
        self.actions_catalog: list[dict[str, Any]] = []
        self.expressions_catalog: list[dict[str, Any]] = []
        actions_json = Path(__file__).resolve().parents[2] / "catalog" / "actions.json"
        if actions_json.is_file():
            data = json.loads(actions_json.read_text(encoding="utf-8"))
            for item in data.get("actions", []):
                self.actions_catalog.append({
                    "name": item["name"],
                    "components": ["visual", "motion"],
                    "light": {"enabled": True},
                    "allowed_postures": list(item.get("allowed_postures", ["STAND"])),
                    "requires_static": bool(item.get("requires_static", True)),
                    "supports_loop": bool(item.get("supports_loop", True)),
                })
                if item.get("has_expression", True):
                    self.expressions_catalog.append({"name": item["name"]})
        if not self.actions_catalog:
            self.actions_catalog = [
                {
                    "name": "SING_A",
                    "components": ["visual", "motion"],
                    "light": {"enabled": True},
                    "allowed_postures": ["STAND"],
                    "requires_static": True,
                    "supports_loop": True,
                }
            ]
            self.expressions_catalog = [{"name": "SING_A"}]

        # Input interrupt state
        self.input_ready: bool = True
        self.input_epoch: str = "epoch-0"
        self.input_active: bool = False
        self._input_counter: int = 0

        # Screen cover & audio focus simulation
        self.screen_covered: bool = False
        self._audio_focus_listeners: list[Callable[[str], None]] = []
        self._screen_cover_listeners: list[Callable[[bool], None]] = []

        # Teleop simulation
        self.teleop_available: bool = True
        self.teleop_max_hz: float = 50.0
        self.teleop_manual_active: bool = False
        self._teleop_preempt_listeners: list[Callable[[str], None]] = []

        # Virtual USB storage
        self.usb_root: Path | None = None
        self.usb_generation: str = ""
        self.usb_revision: int = 0
        self.usb_volume_id: str = ""

        # Data state snapshots (capability_id -> (value_dict, received_monotonic_ns, source_seq))
        ts = now_ns()
        self._states: dict[str, dict[str, Any]] = {}
        self._state_seq: dict[str, int] = {}
        self._subscribers: dict[str, list[Callable[[dict[str, Any]], None]]] = {}
        self._stream_pushers: dict[str, list[Callable[[bytes, dict[str, Any]], None]]] = {}

        # Acceptance and actual power state are independent in the simulator.
        self.power_saving_request: bool | None = None
        self.set_power_saving(False)

        # Default initial states
        self.set_battery(soc_percent=86.5, voltage_mv=24800, current_ma=-1200, charge_state="IDLE")
        self.set_odometry(x=0.0, y=0.0, z=0.35)
        self.set_motion(posture="STANDING", motion="IDLE", body_mode="FIXED_STAND", head_state=0)
        self.set_remote(connection_state="CONNECTED", mode="BLE", battery_percentage=90, distance=1.45, angle=12.5)
        self.set_location(latitude=31.2304, longitude=121.4737, altitude=12.0, accuracy_m=3.5, valid=True)
        self.set_detections([])
        self.set_calibration("left", width=1280, height=720)
        self.set_calibration("right", width=1280, height=720)

        # Default motor firmware versions
        self.motor_versions: list[dict[str, Any]] = [
            {
                "device_type": "motor",
                "device_id": i,
                "name": f"joint_{i}",
                "vendor": "vita-sim",
                "sn": f"SIM-MOTOR-{i:04d}",
                "sw_version": "1.0.0",
                "hw_version": "2.0",
                "protocol_version": "1.0",
                "sdk_version": "1.0.0",
            }
            for i in range(1, 5)
        ]

        # Default camera JPEG
        self.camera_jpeg: dict[str, tuple[bytes, int, int]] = {
            "left": (DEFAULT_JPEG, 1280, 720),
            "right": (DEFAULT_JPEG, 1280, 720),
        }

        # Touch counter
        self._touch_total: int = 0
        self._touch_boot: int = 0

        # Default H.265 Annex B IDR sample (load real VPS+SPS+PPS+IDR fixture when present)
        _h265_fixture = Path(__file__).resolve().parents[1] / "fixtures" / "sample_h265_annexb.h265"
        if _h265_fixture.is_file():
            self.default_h265_au: bytes = _h265_fixture.read_bytes()
        else:
            self.default_h265_au = b"\x00\x00\x00\x01\x40\x01\x0c\x01\xff\xff\x01\x60\x00\x00\x03\x00\x90\x00\x00\x03\x00\x00\x03\x00\x5d\xac\x09"
        # Default 6-channel 16kHz 20ms s16LE PCM frame (320 * 6 * 2 = 3840 bytes)
        self.default_mic_pcm: bytes = b"\x00" * (320 * 6 * 2)
        # Default 1-second ADPCM utterance (63 frames * 131 bytes)
        self.default_remote_adpcm: bytes = b"\x11" * (63 * 131)
        # Fault injection & live visual-debugger state
        self.unavailable_sources: dict[str, str] = {}
        self.robot_pose: dict[str, float] = {"x": 0.0, "y": 0.0, "yaw": 0.0}
        self.pose_history: list[dict[str, float]] = [{"x": 0.0, "y": 0.0, "yaw": 0.0}]
        # World-frame obstacle list: (world_x, world_y, half_extent_m, height_m)
        self.world_obstacles: list[tuple[float, float, float, float]] = [(1.25, 0.05, 0.24, 0.345)]
        # Live hardware output mirror (for web_preview visual debugger)
        self.active_ear_light: dict[str, Any] = {
            "mode": "OFF", "red": 0, "green": 0, "blue": 0, "brightness": 0, "speed": 1.0,
        }
        self.active_action: dict[str, Any] | None = None
        self.active_expression: dict[str, Any] | None = None
        self.active_head: dict[str, float] = {"pitch": 0.0, "yaw": 0.0}
        self.current_screen_image: tuple[bytes, str] | None = None  # (raw_bytes, content_type)
        # Default 128x128 BEV max-z uint8 grid (base_link, 0.1m XY resolution, 0.01m Z resolution)
        self.default_bev_map: bytes = self.render_bev_from_obstacles()
        # Default 640x480 16UC1 little-endian depth map (mm; 0 = invalid on outer border, 1500 mm inside)
        self.default_depth_mm: int = 1500
        self.default_depth_map: bytes = self._build_depth_map(1500)
        self.default_depth_calibration: dict[str, Any] | None = {
            "camera_label": "stereo_right",
            "rectified": True,
            "width": 640,
            "height": 480,
            "dimension_match": True,
            "scale_x": 1.0,
            "scale_y": 1.0,
            "fx": 520.0,
            "fy": 520.0,
            "cx": 320.0,
            "cy": 240.0,
            "extrinsic_b_c": {
                "transform_direction": "camera_to_body",
                "equation": "p_body = R_bc * p_cam + t_bc",
                "orientation_wxyz": [0.5, -0.5, 0.5, -0.5],
                "translation_xyz": [0.22, -0.04, 0.12],
            },
        }
        self._last_init_ts = ts

    # ---- Subscription hooks used by MockVppHost ----

    def register_data_listener(self, capability: str, cb: Callable[[dict[str, Any]], None]) -> None:
        self._subscribers.setdefault(capability, []).append(cb)

    def unregister_data_listener(self, capability: str, cb: Callable[[dict[str, Any]], None]) -> None:
        listeners = self._subscribers.get(capability, [])
        if cb in listeners:
            listeners.remove(cb)

    def register_stream_pusher(self, capability: str, cb: Callable[[bytes, dict[str, Any]], None]) -> None:
        self._stream_pushers.setdefault(capability, []).append(cb)

    def unregister_stream_pusher(self, capability: str, cb: Callable[[bytes, dict[str, Any]], None]) -> None:
        pushers = self._stream_pushers.get(capability, [])
        if cb in pushers:
            pushers.remove(cb)

    def _publish_state(self, capability: str, value: dict[str, Any], *, frame_id: str | None = None) -> None:
        seq = self._state_seq.get(capability, 0) + 1
        self._state_seq[capability] = seq
        record = {
            "value": value,
            "source_sequence": seq,
            "source_timestamp_ns": wall_ns(),
            "source_publish_timestamp_ns": wall_ns(),
            "source_publish_clock": "unknown",
            "source_clock": "unknown",
            "host_received_monotonic_ns": now_ns(),
            "validity": "ok",
            "capability": capability,
            "source_epoch": "sim-epoch-1",
            **({"frame_id": frame_id} if frame_id else {}),
        }
        self._states[capability] = record
        for cb in list(self._subscribers.get(capability, [])):
            cb(record)

    def _publish_event(self, capability: str, value: dict[str, Any]) -> None:
        seq = self._state_seq.get(capability, 0) + 1
        self._state_seq[capability] = seq
        record = {
            "value": value,
            "source_sequence": seq,
            "source_timestamp_ns": wall_ns(),
            "source_publish_timestamp_ns": wall_ns(),
            "source_publish_clock": "unknown",
            "source_clock": "unknown",
            "host_received_monotonic_ns": now_ns(),
            "validity": "ok",
            "capability": capability,
            "source_epoch": "sim-epoch-1",
        }
        for cb in list(self._subscribers.get(capability, [])):
            cb(record)

    def get_state_record(self, capability: str) -> dict[str, Any] | None:
        return self._states.get(capability)

    # ---- Public state & event injection helpers ----

    def set_power_saving(self, enabled: bool) -> None:
        if type(enabled) is not bool:
            raise ValueError("enabled must be a boolean")
        self._publish_state("system.power_state.v1", {"in_power_saving": enabled})

    def set_battery(
        self,
        *,
        soc_percent: float = 85.0,
        soh_percent: float = 98.0,
        voltage_mv: int = 24800,
        current_ma: int = -1200,
        remaining_capacity_mah: int = 4200,
        nominal_capacity_mah: int = 5000,
        charge_state: str = "IDLE",
        charge_source: str = "NONE",
        is_charger_connected: bool = False,
        temperatures_c: tuple[float, ...] = (32.5, 33.0),
    ) -> None:
        self._publish_state("sensor.bms_state.v1", {
            "sensor_timestamp_ns": wall_ns(),
            "request_shutdown": False,
            "vendor": "vita-sim",
            "soc_percent": float(soc_percent),
            "soh_percent": float(soh_percent),
            "voltage_mv": int(voltage_mv),
            "current_ma": int(current_ma),
            "remaining_capacity_mah": int(remaining_capacity_mah),
            "nominal_capacity_mah": int(nominal_capacity_mah),
            "charge_state": charge_state,
            "charge_source": charge_source,
            "is_charger_connected": bool(is_charger_connected),
            "temperatures_c": {"values": list(temperatures_c)},
            "alarm": 0,
        })

    def set_odometry(
        self,
        *,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.35,
        vx: float = 0.0,
        vy: float = 0.0,
        wz: float = 0.0,
        frame_id: str = "odom",
        child_frame_id: str = "base_link",
    ) -> None:
        self._publish_state("navigation.odometry.v1", {
            "sensor_timestamp_ns": wall_ns(),
            "frame_id": frame_id,
            "child_frame_id": child_frame_id,
            "pose_position": {"x": float(x), "y": float(y), "z": float(z)},
            "pose_orientation": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
            "twist": {
                "linear": {"x": float(vx), "y": float(vy), "z": 0.0},
                "angular": {"x": 0.0, "y": 0.0, "z": float(wz)},
            },
            "body_position_in_map": {"x": float(x), "y": float(y), "z": float(z)},
            "body_orientation_in_map": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
            "head_position_in_body": {"x": 0.18, "y": 0.0, "z": 0.12},
            "head_orientation_in_body": {"x": 0.0, "y": 0.0, "z": 0.0, "w": 1.0},
        }, frame_id=frame_id)

    def set_motion(
        self,
        *,
        posture: str = "STANDING",
        motion: str = "IDLE",
        current_action: str = "",
        body_status: str = "IDLE",
        body_mode: str = "FIXED_STAND",
        head_state: int = 0,
    ) -> None:
        t = now_ns()
        meta = {
            "source_timestamp_ns": wall_ns(),
            "host_received_monotonic_ns": t,
            "validity": "ok",
        }
        self._publish_state("motion.state.v1", {
            "posture": {
                "status": "ok",
                "value": {
                    "heartbeat_seq": self._state_seq.get("motion.state.v1", 0) + 1,
                    "posture": posture,
                    "motion": motion,
                    "current_action": current_action,
                    "source": "simulator",
                    "stamp_ns": wall_ns(),
                },
                "metadata": meta,
            },
            "body": {
                "status": "ok",
                "value": {
                    "status": body_status,
                    "mode": body_mode,
                    "mode_str": body_mode,
                    "modify_source": "simulator",
                },
                "metadata": meta,
            },
            "head": {
                "status": "ok",
                "value": {
                    "state": head_state,
                    "current_action": "",
                    "pending_action": "",
                    "fault_reason": "",
                },
                "metadata": meta,
            },
        })

    def set_remote(
        self,
        *,
        connection_state: str = "CONNECTED",
        mode: str = "BLE",
        battery_percentage: int = 88,
        rssi_dbm: int = -55,
        distance: float | None = 1.5,
        angle: float | None = 0.0,
        pitch: float | None = 0.0,
        pos_confidence: int = 92,
    ) -> None:
        meta = {"source_timestamp_ns": wall_ns(), "host_received_monotonic_ns": now_ns(), "validity": "ok"}
        ranging_comp = (
            {
                "status": "ok",
                "value": {
                    "sync_cnt": self._state_seq.get("remote.state.v1", 0) + 1,
                    "distance": float(distance),
                    "angle": float(angle or 0.0),
                    "pitch": float(pitch or 0.0),
                    "rssi": [-55, -57],
                    "pos_confidence": int(pos_confidence),
                    "distance_filtered": float(distance),
                    "angle_filtered": float(angle or 0.0),
                },
                "metadata": meta,
            }
            if distance is not None
            else {"status": "no_data", "value": None, "metadata": None}
        )
        self._publish_state("remote.state.v1", {
            "connection": {
                "status": "ok",
                "value": {
                    "state": connection_state,
                    "mode": mode,
                    "battery_percentage": int(battery_percentage),
                    "rssi_dbm": int(rssi_dbm),
                    "is_charging": False,
                },
                "metadata": meta,
            },
            "ranging": ranging_comp,
        })

    def set_location(
        self,
        *,
        latitude: float = 31.2304,
        longitude: float = 121.4737,
        altitude: float = 10.0,
        accuracy_m: float = 4.0,
        source: str = "GNSS",
        fusion_state: str = "DIRECT_GNSS",
        fix_status: str = "FIX",
        valid: bool = True,
    ) -> None:
        self._publish_state("location.geographic.v1", {
            "sensor_timestamp_ns": wall_ns(),
            "source": source,
            "valid": bool(valid),
            "latitude": float(latitude),
            "longitude": float(longitude),
            "altitude": float(altitude),
            "fix_status": fix_status,
            "service": "GPS",
            "accuracy_m": float(accuracy_m),
            "fusion_state": fusion_state,
            "source_age_ms": 120,
            "used_wifi": False,
            "propagated_by_slam": False,
        })

    def set_detections(
        self,
        detections: list[dict[str, Any]],
        *,
        frame_width: int = 1280,
        frame_height: int = 720,
    ) -> None:
        self._publish_state("perception.detections2d.v1", {
            "detections": detections,
            "frame_width": frame_width,
            "frame_height": frame_height,
            "timestamp_ns": wall_ns(),
            "frame_id": "camera_left",
        })

    def set_calibration(self, camera: str = "left", *, width: int = 1280, height: int = 720) -> None:
        self._publish_state(f"camera.{camera}.calibration.v1", {
            "timestamp": {"sec": int(time.time()), "nsec": 0},
            "frame_id": f"camera_{camera}",
            "width": width,
            "height": height,
            "distortion_model": "plumb_bob",
            "d": [0.0, 0.0, 0.0, 0.0, 0.0],
            "k": [640.0, 0.0, width / 2.0, 0.0, 640.0, height / 2.0, 0.0, 0.0, 1.0],
            "r": [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
            "p": [640.0, 0.0, width / 2.0, 0.0, 0.0, 640.0, height / 2.0, 0.0, 0.0, 0.0, 1.0, 0.0],
            "binning_x": 1,
            "binning_y": 1,
        })

    def set_camera_jpeg(self, payload: bytes, *, camera: str = "left", width: int = 1280, height: int = 720) -> None:
        self.camera_jpeg[camera] = (payload, width, height)

    # ---- Event injection ----

    def emit_touch(self, count: int = 1) -> None:
        self._touch_total += count
        self._touch_boot += count
        self._publish_event("input.touch.v1", {
            "total_count": self._touch_total,
            "since_boot_count": self._touch_boot,
        })

    def emit_button(self, command: str = "SingleClick") -> None:
        self._publish_event("input.buttons.v1", {"command": command})

    def emit_pose(
        self,
        *,
        score: float = 0.91,
        keypoints: list[dict[str, float]] | None = None,
    ) -> None:
        self._publish_event("perception.poses.v1", {
            "class_id": 0,
            "score": float(score),
            "bbox_min": {"x": 0.5, "y": -0.3, "z": 0.0},
            "bbox_max": {"x": 1.2, "y": 0.3, "z": 1.7},
            "keypoints": keypoints or [{"x": 640.0, "y": 240.0, "confidence": 3.2}],
            "frame_id": "camera_left",
            "timestamp_ns": wall_ns(),
        })

    def emit_speech_wakeup(self, word: str = "小维", doa_angle: int = 45, source: str = "DOG") -> None:
        self._publish_event("speech.events.v1", {
            "kind": "wakeup",
            "event": {
                "timestamp_ns": wall_ns(),
                "wakeup_source": source,
                "doa_angle": doa_angle,
                "wakeup_word": word,
                "user_interaction_context": {
                    "user_interaction_id": uuid.uuid4().hex,
                    "source_event_type": "wakeup",
                    "source_timestamp_ns": wall_ns(),
                },
            },
        })

    def emit_speech_asr(self, text: str, *, is_final: bool = True, admitted: bool = True, confidence: float = 0.96, language: str = "zh-CN") -> None:
        self._publish_event("speech.events.v1", {
            "kind": "agent_asr",
            "event": {
                "payload_type": "AsrEvent",
                "payload": {
                    "text": text,
                    "provider": "sim-asr",
                    "is_final": is_final,
                    "admitted": admitted,
                    "confidence": float(confidence),
                    "language": language,
                    "is_reject": False,
                    "mode_epoch": 1,
                },
                "user_interaction_context": {
                    "user_interaction_id": uuid.uuid4().hex,
                    "source_event_type": "asr",
                    "source_timestamp_ns": wall_ns(),
                },
            },
        })

    def emit_speech_capture(self, phase: str = "CaptureStarted", outcome: str = "ok") -> None:
        self._publish_event("speech.events.v1", {
            "kind": "capture",
            "event": {
                "payload_type": phase,
                "event_time_ns": wall_ns(),
                "payload": {
                    "candidate_id": uuid.uuid4().hex[:12],
                    "outcome": outcome,
                },
            },
        })

    # ---- Binary stream injection ----

    def push_h265_frame(self, payload: bytes | None = None, *, camera: str = "left", profile: str = "quarter") -> None:
        suffix = "" if profile == "full" else "." + profile
        cap = f"camera.{camera}.video.h265{suffix}.v1"
        data = payload if payload is not None else self.default_h265_au
        meta = {"camera": camera, "profile": profile, "capture_timestamp_ns": wall_ns()}
        for cb in list(self._stream_pushers.get(cap, [])):
            cb(data, meta)

    def push_mic_pcm(self, pcm: bytes | None = None) -> None:
        data = pcm if pcm is not None else self.default_mic_pcm
        meta = {
            "codec": "pcm_s16le",
            "sample_rate_hz": 16000,
            "channels": 6,
            "channel_layout": ["mic1", "mic2", "mic3", "mic4", "ref1", "ref2"],
            "input_source": "microphone_array",
        }
        for cb in list(self._stream_pushers.get("audio.microphone.v1", [])):
            cb(data, meta)

    def push_remote_utterance(
        self,
        adpcm: bytes | None = None,
        *,
        end_reason: str = "released",
        integrity: str = "complete",
        truncated: bool = False,
        detected_gap: bool = False,
    ) -> None:
        data = adpcm if adpcm is not None else self.default_remote_adpcm
        t = now_ns()
        meta = {
            "utterance_id": uuid.uuid4().hex,
            "source_interaction_id": uuid.uuid4().hex,
            "codec": "ima_adpcm",
            "sample_rate_hz": 16000,
            "channels": 1,
            "observation_started_monotonic_ns": t - 1_000_000_000,
            "first_audio_received_monotonic_ns": t - 950_000_000,
            "released_received_monotonic_ns": t,
            "end_reason": end_reason,
            "integrity": integrity,
            "start_unknown": False,
            "truncated": truncated,
            "detected_gap": detected_gap,
        }
        for cb in list(self._stream_pushers.get("audio.remote.utterances.v1", [])):
            cb(data, meta)

    def push_bev_map(
        self,
        payload: bytes | None = None,
        *,
        width: int = 128,
        height: int = 128,
        channels: int = 64,
        resolution_m: float = 0.1,
        z_resolution_m: float = 0.01,
        x_min_m: float = -6.4,
        y_min_m: float = -6.4,
        z_min_m: float = 0.0,
        z_max_m: float = 0.64,
        source_timestamp_ns: int | None = None,
    ) -> None:
        data = payload if payload is not None else self.default_bev_map
        meta = {
            "encoding": "bev-max-z-u8",
            "frame_id": "base_link",
            "width": width,
            "height": height,
            "channels": channels,
            "resolution_m": resolution_m,
            "z_resolution_m": z_resolution_m,
            "x_min_m": x_min_m,
            "y_min_m": y_min_m,
            "z_min_m": z_min_m,
            "z_max_m": z_max_m,
            "source_timestamp_ns": wall_ns() if source_timestamp_ns is None else source_timestamp_ns,
        }
        for cb in list(self._stream_pushers.get("perception.bev_map.v1", [])):
            cb(data, meta)

    def push_depth_frame(
        self,
        payload: bytes | None = None,
        *,
        width: int = 640,
        height: int = 480,
        frame_id: str = "stereo_right",
        camera_calibration: Any = ...,
    ) -> None:
        data = payload if payload is not None else self.default_depth_map
        cal = self.default_depth_calibration if camera_calibration is ... else camera_calibration
        meta = {
            "encoding": "16UC1",
            "unit": "mm",
            "byte_order": "little",
            "frame_id": frame_id,
            "width": width,
            "height": height,
            "source_timestamp_ns": wall_ns(),
            "camera_calibration": cal,
        }
        for cb in list(self._stream_pushers.get("perception.depth.v1", [])):
            cb(data, meta)

    # ---- USB & Fault injection ----

    def mount_usb(self, directory: str | Path, *, volume_id: str = "SIM-USB-01") -> None:
        self.usb_root = Path(directory).resolve()
        self.usb_generation = uuid.uuid4().hex[:16]
        self.usb_revision += 1
        self.usb_volume_id = volume_id

    def bump_usb_revision(self) -> None:
        if self.usb_root is not None:
            self.usb_revision += 1

    def unmount_usb(self) -> None:
        self.usb_root = None
        self.usb_generation = ""
        self.usb_revision += 1
        self.usb_volume_id = ""

    def trigger_input_interrupt(self) -> str:
        self._input_counter += 1
        self.input_epoch = f"epoch-{self._input_counter}"
        self.input_active = True
        return self.input_epoch

    def preempt_audio_focus(self, reason: str = "focus_lost") -> None:
        for cb in list(self._audio_focus_listeners):
            cb(reason)

    def set_screen_covered(self, covered: bool) -> None:
        self.screen_covered = covered
        for cb in list(self._screen_cover_listeners):
            cb(covered)

    def is_standing_ready(self) -> bool:
        rec = self._states.get("motion.state.v1")
        if not rec:
            return False
        posture_val = rec.get("value", {}).get("posture", {}).get("value", {})
        return posture_val.get("posture") == "STANDING" and posture_val.get("motion") not in ("RECOVERING", "EMERGENCY")

    def preempt_teleop(self, reason: str = "manual_override") -> None:
        for cb in list(self._teleop_preempt_listeners):
            cb(reason)

    # ---- Phase 2: Kinematics, dynamic BEV/Depth synthesis & source fault injection ----

    @staticmethod
    def _build_depth_map(depth_mm: int, width: int = 640, height: int = 480) -> bytes:
        clamped = max(0, min(65535, int(depth_mm)))
        row_zero = b"\x00\x00" * width
        row_mid = (b"\x00\x00" * 8) + (struct.pack("<H", clamped) * (width - 16)) + (b"\x00\x00" * 8)
        return (row_zero * 8) + (row_mid * (height - 16)) + (row_zero * 8)

    def render_bev_from_obstacles(
        self,
        *,
        width: int = 128,
        height: int = 128,
        resolution_m: float = 0.1,
        z_resolution_m: float = 0.01,
        x_min_m: float = -6.4,
        y_min_m: float = -6.4,
        z_min_m: float = 0.0,
    ) -> bytes:
        """Project world obstacles into base_link 128x128 max-z uint8 grid."""
        buf = bytearray(width * height)
        rx = self.robot_pose["x"]
        ry = self.robot_pose["y"]
        yaw = self.robot_pose["yaw"]
        cos_y = math.cos(-yaw)
        sin_y = math.sin(-yaw)

        for ox, oy, half_ext, h_m in self.world_obstacles:
            dx = ox - rx
            dy = oy - ry
            # Rotate into robot base_link frame (+X forward, +Y left)
            bx = cos_y * dx - sin_y * dy
            by = sin_y * dx + cos_y * dy
            level = max(1, min(64, int(round((h_m - z_min_m) / z_resolution_m + 0.5))))
            r_min = max(0, int(math.floor((bx - half_ext - x_min_m) / resolution_m)))
            r_max = min(height - 1, int(math.floor((bx + half_ext - x_min_m) / resolution_m)))
            c_min = max(0, int(math.floor((by - half_ext - y_min_m) / resolution_m)))
            c_max = min(width - 1, int(math.floor((by + half_ext - y_min_m) / resolution_m)))
            for r in range(r_min, r_max + 1):
                row_off = r * width
                for c in range(c_min, c_max + 1):
                    if level > buf[row_off + c]:
                        buf[row_off + c] = level
        return bytes(buf)

    def set_bev_obstacle(self, x_m: float, y_m: float, *, height_m: float = 0.345, half_extent_m: float = 0.24) -> None:
        self.world_obstacles = [(float(x_m), float(y_m), float(half_extent_m), float(height_m))]
        self.default_bev_map = self.render_bev_from_obstacles()
        self.push_bev_map()

    def set_depth_distance_mm(self, depth_mm: int) -> None:
        self.default_depth_mm = max(0, min(65535, int(depth_mm)))
        self.default_depth_map = self._build_depth_map(self.default_depth_mm)
        self.push_depth_frame()

    def set_depth_calibration(self, calibration: dict[str, Any] | None) -> None:
        self.default_depth_calibration = calibration
        self.push_depth_frame()

    def inject_source_fault(self, capability: str, code: str = "NO_DATA") -> None:
        self.unavailable_sources[capability] = code

    def clear_source_fault(self, capability: str) -> None:
        self.unavailable_sources.pop(capability, None)

    def apply_teleop_step(self, vx: float, vy: float, wz: float, dt: float) -> dict[str, float]:
        """Integrate normalized joystick input into 2D odometry and refresh base_link BEV."""
        dt = max(0.0, min(dt, 0.5))
        lin_x = vx * 0.8  # m/s scale
        lin_y = vy * 0.5  # m/s scale
        ang_z = wz * 1.2  # rad/s scale
        yaw = self.robot_pose["yaw"]
        self.robot_pose["x"] += (lin_x * math.cos(yaw) - lin_y * math.sin(yaw)) * dt
        self.robot_pose["y"] += (lin_x * math.sin(yaw) + lin_y * math.cos(yaw)) * dt
        self.robot_pose["yaw"] = math.atan2(math.sin(yaw + ang_z * dt), math.cos(yaw + ang_z * dt))
        snap = {
            "x": round(self.robot_pose["x"], 4),
            "y": round(self.robot_pose["y"], 4),
            "yaw": round(self.robot_pose["yaw"], 4),
        }
        self.pose_history.append(snap)
        if len(self.pose_history) > 300:
            del self.pose_history[:-300]
        self.set_odometry(
            x=self.robot_pose["x"],
            y=self.robot_pose["y"],
            z=0.35,
            vx=lin_x,
            vy=lin_y,
            wz=ang_z,
        )
        self.default_bev_map = self.render_bev_from_obstacles()
        return snap
