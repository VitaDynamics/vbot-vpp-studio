# Simulator Replay Scenarios (`simulator/scenarios`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Declarative JSON timelines replayed deterministically against `MockVppHost` via `--scenario`:

- [`low_battery_and_interrupt.json`](low_battery_and_interrupt.json) — Battery drop (85% → 18%), speech wakeup, head touch, and user input interrupt.
- [`obstacle_approach_and_teleop_preempt.json`](obstacle_approach_and_teleop_preempt.json) — Approaching BEV obstacle, depth distance shift, nullable `camera_calibration` degradation, and teleop manual override preemption.

## Usage

```bash
python3 tools/cli/vpp_dev.py sim apps/my-app \
  --scenario simulator/scenarios/low_battery_and_interrupt.json \
  --duration 2 \
  --report /tmp/sim-report.json
```
