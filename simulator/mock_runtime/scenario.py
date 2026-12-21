"""Declarative timeline scenario replay engine for MockVppHost."""
from __future__ import annotations

import asyncio
import json
import math
from pathlib import Path
from typing import Any

from .host import MockVppHost


class ScenarioAssertionError(ValueError):
    """The simulated app did not satisfy a declared observation."""


def _check_observations(host: MockVppHost, params: dict, step: int) -> None:
    """Only compare declared fields. Never evaluate expressions or log expected text."""
    if (not isinstance(params, dict) or not params
            or params.keys() - {"counts", "last_speech_contains", "ready_called"}):
        raise ValueError(f"Invalid scenario assertion at step {step}")
    report = host.build_report()
    if "ready_called" in params:
        if type(params["ready_called"]) is not bool:
            raise ValueError("Expected ready_called to be a boolean")
        if report["ready_called"] != params["ready_called"]:
            raise ScenarioAssertionError(f"Step {step}: ready_called mismatch")
    if "counts" in params:
        counts = params["counts"]
        if not isinstance(counts, dict) or not counts:
            raise ValueError("Expected non-empty counts")
        for name, expected in counts.items():
            if name not in report["counts"] or type(expected) is not int or expected < 0:
                raise ValueError(f"Invalid counter or value at step {step}")
            actual = report["counts"][name]
            if actual != expected:
                raise ScenarioAssertionError(f"Step {step}: {name} expected {expected}, got {actual}")
    if "last_speech_contains" in params:
        phrase = params["last_speech_contains"]
        if not isinstance(phrase, str) or not phrase:
            raise ValueError("Expected non-empty last_speech_contains")
        if not host.audit.speeches or phrase not in host.audit.speeches[-1]["text"]:
            raise ScenarioAssertionError(f"Step {step}: last speech did not match")


def load_scenario(path: str | Path) -> dict[str, Any]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        raise ValueError("Scenario JSON must be an object with a 'steps' list")
    return data


async def run_scenario(
    host: MockVppHost,
    scenario: dict[str, Any] | str | Path,
    *,
    time_scale: float = 1.0,
) -> list[dict[str, Any]]:
    """Replay timed sensor, event, and fault-injection steps against MockVppHost."""
    data = load_scenario(scenario) if isinstance(scenario, (str, Path)) else scenario
    steps = sorted(data.get("steps", []), key=lambda s: float(s.get("at_ms", 0)))
    dev = host.device
    audit = host.audit
    scale = max(0.0, float(time_scale))
    cal_backup = dev.default_depth_calibration
    executed: list[dict[str, Any]] = []

    elapsed_ms = 0.0
    for index, step in enumerate(steps, 1):
        at_ms = float(step.get("at_ms", elapsed_ms))
        if not math.isfinite(at_ms) or at_ms < 0:
            raise ValueError(f"Invalid time at step {index}")
        wait_ms = max(0.0, at_ms - elapsed_ms)
        if wait_ms > 0 and scale > 0:
            await asyncio.sleep((wait_ms / 1000.0) * scale)
        elapsed_ms = at_ms

        action = str(step.get("action", ""))
        params = step.get("params", {}) or {}
        if action == "assert":
            _check_observations(host, params, index)
            host.assertions_passed += 1
            params = {"passed": True}
        elif action == "battery":
            dev.set_battery(
                soc_percent=float(params.get("soc_percent", 80.0)),
                charge_state=str(params.get("charge_state", "IDLE")),
            )
        elif action == "posture":
            dev.set_motion(
                posture=str(params.get("posture", "STANDING")),
                motion=str(params.get("motion", "IDLE")),
            )
        elif action == "odometry":
            dev.set_odometry(
                x=float(params.get("x", 0.0)),
                y=float(params.get("y", 0.0)),
                z=float(params.get("z", 0.35)),
                vx=float(params.get("vx", 0.0)),
                vy=float(params.get("vy", 0.0)),
                wz=float(params.get("wz", 0.0)),
            )
        elif action == "touch":
            dev.emit_touch()
        elif action == "button":
            dev.emit_button(str(params.get("button", "SHORT_PRESS")))
        elif action == "wakeup":
            dev.emit_speech_wakeup(
                word=str(params.get("word", "小维")),
                doa_angle=int(params.get("doa_angle", 45)),
            )
        elif action == "asr":
            dev.emit_speech_asr(text=str(params.get("text", "")))
        elif action == "pose":
            dev.emit_pose()
        elif action == "input_interrupt":
            dev.trigger_input_interrupt()
        elif action == "audio_preempt":
            dev.preempt_audio_focus(str(params.get("reason", "focus_lost")))
        elif action == "screen_cover":
            dev.set_screen_covered(bool(params.get("covered", True)))
        elif action == "teleop_preempt":
            dev.preempt_teleop(str(params.get("reason", "manual_override")))
        elif action == "bev_obstacle":
            dev.set_bev_obstacle(
                float(params.get("x_m", 1.0)),
                float(params.get("y_m", 0.0)),
                height_m=float(params.get("height_m", 0.35)),
            )
        elif action == "depth_distance":
            dev.set_depth_distance_mm(int(params.get("distance_mm", 1200)))
        elif action == "depth_calib":
            enabled = bool(params.get("enabled", True))
            dev.set_depth_calibration(cal_backup if enabled else None)
        elif action == "source_fault":
            dev.inject_source_fault(str(params["capability"]), str(params.get("code", "NO_DATA")))
        elif action == "clear_source_fault":
            dev.clear_source_fault(str(params["capability"]))
        elif action == "h265_frame":
            dev.push_h265_frame(camera=str(params.get("camera", "left")), profile=str(params.get("profile", "quarter")))
        elif action == "mic_pcm":
            dev.push_mic_pcm()
        elif action == "remote_utterance":
            dev.push_remote_utterance(end_reason=str(params.get("end_reason", "released")))
        else:
            raise ValueError(f"Unsupported scenario action: {action}")

        ev = audit.record_event("scenario", f"@{int(at_ms)}ms {action} {params}", at_ms=at_ms, action=action, params=params)
        executed.append(ev)
    return executed
