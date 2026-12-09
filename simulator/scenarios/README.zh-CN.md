# 模拟器回放场景剧本（`simulator/scenarios`）

<p align="center"><a href="README.md">English</a> | 中文</p>

声明式 JSON 时间轴剧本，可通过 `--scenario` 在本地模拟器中确定性回放，配合 `--report` 生成结构化 JSON 验收报告：

- [`low_battery_and_interrupt.json`](low_battery_and_interrupt.json) — 电量由 85% 跌至 18%、语音唤醒、摸头与用户输入打断。
- [`obstacle_approach_and_teleop_preempt.json`](obstacle_approach_and_teleop_preempt.json) — 前方 BEV 障碍物逼近、深度距离变化、深度标定缺失降级（`camera_calibration=None`）与遥控器人工接管抢占。

## 用法示例

```bash
python3 tools/cli/vpp_dev.py sim apps/my-app \
  --scenario simulator/scenarios/low_battery_and_interrupt.json \
  --duration 2 \
  --report /tmp/sim-report.json
```
