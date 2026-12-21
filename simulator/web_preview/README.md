# Visual Simulator Debugger (`simulator/web_preview`)

<p align="center">English | <a href="README.zh-CN.md">Simplified Chinese</a></p>

Zero-dependency, offline-ready browser visual debugger for VPP applications running under `simulator/mock_runtime`.

The debugger starts in English. Use the language menu in the top bar to switch to Simplified Chinese. With cookies enabled, the debugger and workspace remember the same choice in this browser. App output and user input keep their original language.

## Features

- **854×480 Virtual Screen**: renders uploaded/staged JPEG/PNG/GIF content, expression overlay, and screen cover state.
- **Ear-Light, Action, Head & TTS Monitor**: visualizes RGB ear-light mode/color, active action/expression presets, head pitch/yaw, and TTS subtitles.
- **3D Obstacle Map & 2D Teleop Trajectory**: live 128×128 `base_link` elevation grid, depth distance/calibration status, and odometry trajectory.
- **Interactive Fault & Event Injection**: sliders and buttons for battery SOC, posture, head touch, remote button, wakeup/ASR, pose, input interrupt, audio preemption, screen cover, teleop preemption, and depth calibration degradation.
- **Gateway Quick Link**: direct link to the simulated `:9080` reverse-proxy URL (`/apps/<app_id>/web/`).

## Debugging workflow

Switch between the robot-relative occupancy map and world-frame trajectory. Drag to orbit, right-drag or Shift-drag to pan, scroll or pinch to zoom and double-click to reset. The top view keeps +X forward and +Y left. The height label shows the highest occupied cell.

The offline quadruped is a simplified VBOT Lab VbotBaboEDU model. The head follows simulated pitch and yaw. Standing and lying use preset leg angles. Use the model to inspect relative position and heading. It is unsuitable for precise collision checks.

The viewer uses the landscape orientation. It displays source images using the app's `fit` and `background` settings and follows manual slide changes. The device handles rotation to its internal 480×854 panel frame.

Choose a PNG, JPEG or GIF up to 32 MiB or drop it on the display to compare contain and center-crop modes locally. The app continues running behind the preview. Return to the simulation to see its current output.

Adjust the inputs, send an ASR transcript or toggle a fault. The device screen can open full-screen. On narrow displays, use the tabs below the map to switch between inputs, outputs and events. Pausing or clearing the event list only affects the browser view. The JSON export contains aggregate statistics. For raw events use a [detailed local report](../README.md).

## Usage

```bash
python3 tools/cli/vpp_dev.py sim apps/my-app --ui
```
