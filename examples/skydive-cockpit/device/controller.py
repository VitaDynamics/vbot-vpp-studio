"""Skydive-friendly discrete teleop, safety brake, actions, head control, and TTS controller."""
from __future__ import annotations

import asyncio
import time
import uuid
from typing import Any

from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot

from perception import PerceptionHub

# Curated subset of the 22 verified VPP 1.0.0 preset actions/expressions
CURATED_ACTIONS: list[tuple[str, str]] = [
    ("EXCITED_B", "兴奋"),
    ("LOVE", "喜爱"),
    ("SURPRISE", "惊讶"),
    ("DOUBT", "疑惑"),
    ("SING_A", "唱歌"),
    ("SIT_WITHHEAD", "坐下抬头"),
    ("LOOK_AROUND_B", "环顾四周"),
]

# Bounded discrete step presets tailored for Computer Use Agents (single click -> crisp stop)
MOVE_PRESETS: dict[str, dict[str, Any]] = {
    "forward": {"label": "FORWARD 1.0m", "vx": 0.55, "vy": 0.0, "wz": 0.0, "duration_ms": 1850},
    "creep": {"label": "CREEP 0.25m", "vx": 0.28, "vy": 0.0, "wz": 0.0, "duration_ms": 800},
    "backward": {"label": "BACK 0.3m", "vx": -0.35, "vy": 0.0, "wz": 0.0, "duration_ms": 850},
    "turn_left": {"label": "TURN LEFT 90°", "vx": 0.0, "vy": 0.0, "wz": 0.70, "duration_ms": 2100},
    "turn_right": {"label": "TURN RIGHT 90°", "vx": 0.0, "vy": 0.0, "wz": -0.70, "duration_ms": 2100},
    "strafe_left": {"label": "STRAFE LEFT", "vx": 0.0, "vy": 0.38, "wz": 0.0, "duration_ms": 800},
    "strafe_right": {"label": "STRAFE RIGHT", "vx": 0.0, "vy": -0.38, "wz": 0.0, "duration_ms": 800},
}

# (pitch, yaw, label) in radians. Positive pitch looks down, positive yaw looks to the robot's left.
HEAD_PRESETS: dict[str, tuple[float, float, str]] = {
    "center": (0.0, 0.0, "HEAD CENTER"),
    "up": (-0.28, 0.0, "HEAD UP"),
    "down": (0.22, 0.0, "HEAD DOWN"),
    "left": (0.0, 0.45, "HEAD LEFT"),
    "right": (0.0, -0.45, "HEAD RIGHT"),
}


class CockpitController:
    """Serializes discrete driving steps, enforces auto-brake safety, and tracks HUD status."""

    def __init__(self, robot: Robot, perception: PerceptionHub) -> None:
        self.robot = robot
        self.perception = perception

        self._cmd_lock = asyncio.Lock()
        self._active_task_id: str | None = None
        self._active_teleop: Any = None
        self._active_op_task: asyncio.Task[Any] | None = None

        self.auto_brake: bool = True
        self.brake_threshold_m: float = 0.45
        self.teleop_status: str = "READY"
        self.last_cmd: str = "IDLE"
        self.last_result: str = "READY"
        self.last_cmd_ts: float = time.time()
        self.available_actions: list[dict[str, str]] = [
            {"name": name, "label": label} for name, label in CURATED_ACTIONS
        ]

    async def initialize(self) -> None:
        """Intersect curated action presets with robot runtime capabilities and set standby ear light."""
        try:
            caps = await self.robot.capabilities(CallContext.new())
            supported = {item["name"] for item in caps.get("actions", []) if isinstance(item, dict) and "name" in item}
            if supported:
                filtered = [{"name": n, "label": l} for n, l in CURATED_ACTIONS if n in supported]
                if filtered:
                    self.available_actions = filtered
        except AppError:
            pass
        await self._set_ear_light(36, 178, 255, mode="BREATHING", duration_ms=8000)

    async def _set_ear_light(
        self, r: int, g: int, b: int, *, mode: str = "FIXEDCOLOR", duration_ms: int = 3500
    ) -> None:
        try:
            await self.robot.ear_light.set(
                uuid.uuid4().hex,
                CallContext.new(),
                red=r,
                green=g,
                blue=b,
                brightness=220,
                speed=2.0,
                mode=mode,
                duration_ms=duration_ms,
            )
        except AppError:
            pass

    def _record(self, cmd: str, result: str, *, teleop_status: str | None = None) -> None:
        self.last_cmd = cmd
        self.last_result = result
        self.last_cmd_ts = time.time()
        if teleop_status is not None:
            self.teleop_status = teleop_status

    async def emergency_stop(self) -> dict[str, Any]:
        """Immediately halt teleop and cancel any running robot task."""
        if self._active_op_task and not self._active_op_task.done():
            self._active_op_task.cancel()
        teleop = self._active_teleop
        if teleop is not None:
            try:
                await teleop.stop()
            except Exception:
                pass
        if self._active_task_id:
            try:
                await self.robot.cancel_task(self._active_task_id, CallContext.new())
            except Exception:
                pass
            self._active_task_id = None
        self._record("STOP ALL", "STOPPED", teleop_status="STOPPED")
        await self._set_ear_light(255, 64, 64, mode="FLASHING", duration_ms=2500)
        return {"ok": True, "state": "stopped"}

    async def execute_move(
        self,
        *,
        preset: str | None = None,
        vx: float | None = None,
        vy: float | None = None,
        wz: float | None = None,
        duration_ms: int | None = None,
    ) -> dict[str, Any]:
        """Run one bounded discrete teleop step with optional front obstacle auto-brake."""
        if preset is not None:
            spec = MOVE_PRESETS.get(preset)
            if spec is None:
                return {"ok": False, "code": "BAD_REQUEST", "message": f"Unknown move preset: {preset}"}
            vx = float(spec["vx"])
            vy = float(spec["vy"])
            wz = float(spec["wz"])
            duration_ms = int(spec["duration_ms"])
            label = str(spec["label"])
        else:
            vx = max(-1.0, min(1.0, float(vx or 0.0)))
            vy = max(-1.0, min(1.0, float(vy or 0.0)))
            wz = max(-1.0, min(1.0, float(wz or 0.0)))
            duration_ms = max(150, min(3000, int(duration_ms or 800)))
            label = f"MOVE({vx:+.2f},{vy:+.2f},{wz:+.2f}) {duration_ms}ms"

        # Auto-brake check before moving forward
        clearance = self.perception.front_clearance_m
        if self.auto_brake and vx > 0.0 and clearance is not None and clearance < self.brake_threshold_m:
            msg = f"AUTO-BRAKE: obstacle at {clearance:.2f}m (< {self.brake_threshold_m:.2f}m); turn or back up first"
            self._record(label, f"BLOCKED ({clearance:.2f}m)", teleop_status="AUTO_BRAKE")
            await self._set_ear_light(255, 56, 56, mode="FLASHING", duration_ms=2500)
            return {"ok": False, "code": "AUTO_BRAKE_BLOCKED", "message": msg, "clearance_m": clearance}

        async with self._cmd_lock:
            task_id = uuid.uuid4().hex
            self._active_task_id = task_id
            self._record(label, "RUNNING", teleop_status="ACTIVE")
            await self._set_ear_light(46, 224, 128, mode="PULSE", duration_ms=duration_ms + 800)
            started = time.monotonic()
            try:
                async with self.robot.teleop.session(task_id, CallContext.new()) as session:
                    self._active_teleop = session
                    # Chunk forward steps into 200ms slices so auto-brake can interrupt mid-step
                    if self.auto_brake and vx > 0.0:
                        remaining = duration_ms
                        while remaining > 0:
                            cur_clear = self.perception.front_clearance_m
                            if cur_clear is not None and cur_clear < self.brake_threshold_m:
                                await session.stop()
                                msg = f"AUTO-BRAKE mid-step at {cur_clear:.2f}m"
                                self._record(label, f"BRAKED ({cur_clear:.2f}m)", teleop_status="AUTO_BRAKE")
                                await self._set_ear_light(255, 56, 56, mode="FLASHING", duration_ms=2500)
                                return {"ok": False, "code": "AUTO_BRAKE_BLOCKED", "message": msg}
                            slice_ms = min(220, remaining)
                            await session.move_for(vx=vx, vy=vy, wz=wz, duration_ms=slice_ms)
                            remaining -= slice_ms
                    else:
                        await session.move_for(vx=vx, vy=vy, wz=wz, duration_ms=duration_ms)
                    await session.stop()
                    final_state = await session.state()
                elapsed = round(time.monotonic() - started, 2)
                self._record(label, f"DONE ({elapsed}s)", teleop_status="READY")
                await self._set_ear_light(36, 178, 255, mode="BREATHING", duration_ms=6000)
                return {"ok": True, "label": label, "elapsed_s": elapsed, "teleop_state": final_state}
            except asyncio.CancelledError:
                self._record(label, "STOPPED", teleop_status="STOPPED")
                return {"ok": False, "code": "CANCELLED", "message": "Stopped by operator"}
            except AppError as exc:
                status = "PREEMPTED" if exc.code == "TELEOP_PREEMPTED" else exc.code
                self._record(label, f"ERR:{exc.code}", teleop_status=status)
                await self._set_ear_light(255, 170, 40, mode="FLASHING", duration_ms=2500)
                return {"ok": False, "code": exc.code, "message": str(exc)}
            finally:
                self._active_teleop = None
                self._active_task_id = None

    async def execute_posture(self, posture: str) -> dict[str, Any]:
        if posture not in ("stand", "lie_down"):
            return {"ok": False, "code": "BAD_REQUEST", "message": "posture must be 'stand' or 'lie_down'"}
        label = "STAND UP" if posture == "stand" else "LIE DOWN"
        async with self._cmd_lock:
            task_id = uuid.uuid4().hex
            self._active_task_id = task_id
            self._record(label, "RUNNING")
            try:
                if posture == "stand":
                    op = await self.robot.motion.stand(task_id, CallContext.new())
                else:
                    op = await self.robot.motion.lie_down(task_id, CallContext.new())
                res = await op.wait(timeout=15)
                self._record(label, "DONE", teleop_status="READY")
                return {"ok": True, "label": label, "result": res}
            except AppError as exc:
                self._record(label, f"ERR:{exc.code}")
                return {"ok": False, "code": exc.code, "message": str(exc)}
            finally:
                self._active_task_id = None

    async def execute_head(self, direction: str) -> dict[str, Any]:
        spec = HEAD_PRESETS.get(direction)
        if spec is None:
            return {"ok": False, "code": "BAD_REQUEST", "message": f"Unknown head direction: {direction}"}
        pitch, yaw, label = spec
        async with self._cmd_lock:
            task_id = uuid.uuid4().hex
            self._active_task_id = task_id
            self._record(label, "RUNNING")
            try:
                op = await self.robot.motion.head(pitch, yaw, task_id, CallContext.new(), duration_ms=800)
                res = await op.wait(timeout=8)
                self._record(label, "DONE")
                return {"ok": True, "label": label, "result": res}
            except AppError as exc:
                self._record(label, f"ERR:{exc.code}")
                return {"ok": False, "code": exc.code, "message": str(exc)}
            finally:
                self._active_task_id = None

    async def execute_action(self, name: str, *, components: str = "all") -> dict[str, Any]:
        allowed = {item["name"] for item in self.available_actions}
        if name not in allowed:
            return {"ok": False, "code": "BAD_REQUEST", "message": f"Unsupported action preset: {name}"}
        if components not in ("all", "motion", "visual"):
            components = "all"
        label = f"ACTION:{name}"
        async with self._cmd_lock:
            task_id = uuid.uuid4().hex
            self._active_task_id = task_id
            self._record(label, "RUNNING")
            await self._set_ear_light(192, 92, 255, mode="GRADIENT", duration_ms=4000)
            try:
                if components == "visual":
                    op = await self.robot.expression.show(name, task_id, CallContext.new(), duration_ms=4000)
                else:
                    op = await self.robot.actions.play(name, task_id, CallContext.new(), components=components)
                res = await op.wait(timeout=15)
                self._record(label, "DONE")
                await self._set_ear_light(36, 178, 255, mode="BREATHING", duration_ms=6000)
                return {"ok": True, "label": label, "result": res}
            except AppError as exc:
                self._record(label, f"ERR:{exc.code}")
                return {"ok": False, "code": exc.code, "message": str(exc)}
            finally:
                self._active_task_id = None

    async def execute_speak(self, text: str) -> dict[str, Any]:
        clean = " ".join(text.strip().split())
        if not clean:
            return {"ok": False, "code": "BAD_REQUEST", "message": "Text must not be empty"}
        # VPP 1.0.0 TTS single-utterance cap is 80 characters
        clean = clean[:80]
        label = f"SPEAK:{clean[:18]}"
        task_id = uuid.uuid4().hex
        self._record(label, "SPEAKING")
        try:
            res = await self.robot.speak(task_id, clean, CallContext.new())
            self._record(label, "DONE")
            return {"ok": True, "text": clean, "result": res}
        except AppError as exc:
            self._record(label, f"ERR:{exc.code}")
            return {"ok": False, "code": exc.code, "message": str(exc)}

    def status_dict(self) -> dict[str, Any]:
        return {
            "auto_brake": self.auto_brake,
            "brake_threshold_m": self.brake_threshold_m,
            "teleop_status": self.teleop_status,
            "last_cmd": self.last_cmd,
            "last_result": self.last_result,
            "last_cmd_ts": self.last_cmd_ts,
            "available_actions": list(self.available_actions),
        }
