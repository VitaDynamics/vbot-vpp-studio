# Visual Simulator Debugger (`simulator/web_preview`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Zero-dependency, offline-ready browser visual debugger for VPP applications running under `simulator/mock_runtime`.

## Features

- **480×854 Virtual Screen**: renders uploaded/staged JPEG/PNG/GIF content, expression overlay, and screen cover state.
- **Ear-Light, Action, Head & TTS Monitor**: visualizes RGB ear-light mode/color, active action/expression presets, head pitch/yaw, and TTS subtitles.
- **BEV 128×128 Heatmap & 2D Teleop Trajectory**: live `base_link` occupancy grid, depth distance/calibration status, and odometry trajectory.
- **Interactive Fault & Event Injection**: sliders and buttons for battery SOC, posture, head touch, remote button, wakeup/ASR, pose, input interrupt, audio preemption, screen cover, teleop preemption, and depth calibration degradation.
- **Gateway Quick Link**: direct link to the simulated `:9080` reverse-proxy URL (`/apps/<app_id>/web/`).

## Usage

```bash
python3 tools/cli/vpp_dev.py sim apps/my-app --ui
```
