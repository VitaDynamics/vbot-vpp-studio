# VPP Local Simulator (`simulator/mock_runtime`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Run and test **unmodified** VPP 1.0.0 applications locally on your workstation without a physical robot.

The [Windows bundle](../docs/windows.md) uses authenticated loopback TCP for all eight channels, with bounded binary image uploads. Unix hosts default to Unix sockets and descriptor passing. To test the alternate transport on Unix, set `VPP_SIM_TRANSPORT=tcp`. The simulator starts unmodified apps through an explicit child bootstrap. Real device IPC is unchanged.

## Core Capabilities (Phase 1 & Phase 2 Complete)

1. **Protocol-Faithful Host Emulation (`MockVppHost`)**:
   - Full control channel (`runtime.ready`, `service_state`, `capabilities`, `actions`, `expression`, `ear_light`, `motion`, `teleop`, `tts.speak`, `watch_input`, `cancel_task`).
   - Normalized joystick teleop (`robot.teleop.v1`: posture admission, deadzone, rate limiting, body-motion mutual exclusion, 200 ms auto-zero / 1 s disconnect / 30 s idle watchdogs, live 2D kinematics feedback into `odometry` and `bev_map`, and manual preemption via `host.device.preempt_teleop()`).
   - Binary PCM audio streaming and audio focus arbitration (`AudioFocusState`, `watch_focus`).
   - Virtual read-only USB storage (mount any local directory) and platform audio file playback (`FilePlayback`, volume, seamless continuation).
   - Screen still image / GIF / slideshow / transitions (including `SCM_RIGHTS` file-descriptor byte uploads) and local video playback (`VideoPlayback`).
   - Device data & binary media streams (7 state readers, 4 event streams, motor firmware & camera calibration queries, stereo JPEG capture with 1 Hz rate limiting, H.265 stream, BEV occupancy grid `perception.bev_map.v1`, rectified 16UC1 depth `perception.depth.v1` with nullable calibration degradation, microphone PCM, remote ADPCM) plus per-capability `max_hz` upper-bound `BAD_REQUEST` enforcement, `DataPace` fractional sampling, periodic stream ticking (`--stream-hz`), per-run session quotas, and `NO_DATA`/`STALE_DATA` source fault injection.
   - **Strict capability enforcement by default**: calling any API whose capability is missing from `manifest.json` raises `CAPABILITY_NOT_DECLARED`.
2. **Zero-Modification App Runner & Simulated `:9080` Reverse-Proxy Gateway (`SimAppProcess` / `SimHttpGateway`)**:
   - Automatically injects the simulated runtime environment so real apps call `Runtime.from_env()` unchanged.
   - Exposes LAN HTTP apps through a local reverse-proxy gateway (`sim.gateway_url()`) that strips `/apps/<app_id>/<service>/`, probes `GET /` (`< 500`), streams SSE transparently, returns `503` when unready, and returns `404` for buggy root-absolute `/api/...` frontend calls.
   - Detects internal MCP readiness automatically and supports one-shot CLI MCP tool invocations with structured JSON output.
   - For a launched application, `runtime.service_state(name).state` stays `preparing` until the gateway probe succeeds. It then becomes `ready`, and becomes `revoked` when the route is withdrawn. A failed startup probe raises `SERVICE_NOT_READY`. A standalone `MockVppHost` with no gateway uses `runtime.ready()` as the readiness signal.
3. **Offline Visual Debugger (`simulator/web_preview/`, `--ui`)**:
   - Pure-stdlib browser debugger showing the live 854×480 virtual screen, RGB ear-light visualizer, active action/expression/head/TTS subtitles, 3D obstacle map from the 128×128 BEV grid, 2D odometry/teleop trajectory, interactive event/fault injection controls, and live SSE audit timeline.
4. **Declarative Scenario Replay & Structured Reports (`simulator/scenarios/`, `--scenario`, `--report`)**:
   - Replay reproducible multi-sensor timelines (low battery, approaching obstacles, depth calibration loss, teleop preemption) and write structured JSON audit reports for CI and Coding Agent assertions.

## Headless simulation

On Windows, Linux and macOS, run `python vpp.py doctor` from the checkout root. Use `python vpp.py verify apps/my-app --report dist/audit.json` for automated checks or `python vpp.py sim apps/my-app --duration 2` for simulation alone. Long temporary paths automatically select loopback TCP by default. See [setup](../skills/vpp-workspace-setup/SKILL.md).

## Scenario assertions and reports

Simulation and app tests use separate temporary project copies. Relative writes disappear with each copy. Code still runs with the current user's privileges, so only run trusted apps.

For an app that speaks a Chinese battery warning exactly once, save this scenario as `low.json`. The assertions check cumulative requests and the latest utterance at two points in time. Audible playback needs separate device verification.

```json
{
  "steps": [
    {"at_ms": 0, "action": "battery", "params": {"soc_percent": 15}},
    {"at_ms": 1500, "action": "assert", "params": {"counts": {"speeches": 1}, "last_speech_contains": "电量"}},
    {"at_ms": 3000, "action": "assert", "params": {"counts": {"speeches": 1}}}
  ]
}
```

Run `python vpp.py verify apps/my-app --scenario low.json --report dist/audit.json`. Assertions support `ready_called`, nonnegative integers in `counts` and `last_speech_contains`. A mismatch stops packaging. Choose timings suitable for the app.

The default summary includes app ID, version, readiness, counts and the number of assertions passed. Use `--detailed-report` only when raw speech, operation parameters and events are needed. Local tool responses and test logs may contain personal information. Save reports outside the project. You can reuse a Studio report path. Scenarios and unrelated JSON are protected.

## Directory Layout

- `simulator/mock_runtime/host.py`: Protocol-faithful `MockVppHost` covering control, PCM, FD image upload, data/media streams, `DataPace`, teleop watchdogs, quotas, and capability gating.
- `simulator/mock_runtime/state.py`: Virtual robot state machine `VirtualDeviceState`, `DataPace`, `AuditLog`, 2D teleop kinematics, and dynamic BEV/depth synthesis.
- `simulator/mock_runtime/gateway.py`: Simulated `:9080` reverse-proxy gateway (`SimHttpGateway`) with `/apps/<app_id>/<service>/` prefix stripping, `GET /` probing, and SSE pass-through.
- `simulator/mock_runtime/scenario.py` & `simulator/scenarios/`: Declarative timeline replay engine and built-in multi-sensor scenarios.
- `simulator/mock_runtime/runner.py` / `__main__.py`: `SimAppProcess` and CLI entry point (`--ui`, `--scenario`, `--report`, `--stream-hz`, `--gateway-port`).
- `simulator/web_preview/`: Zero-dependency browser visual debugger (`WebPreviewServer` + `index.html`).
- `simulator/fixtures/`: Standard test fixtures (`sample_16k_mono.wav`, `sample_tone_16k.wav`, `sample_image.jpg`, `sample_anim.gif`, `sample_anim_multiframe.gif`, `sample_h265_annexb.h265`) ready to mount via `--usb-dir`.

## Quick Usage

```bash
# Run a LAN Web or MCP app with visual debugger & built-in fixtures mounted as virtual USB
python vpp.py sim apps/my-app --usb-dir ./simulator/fixtures --ui

# Replay a deterministic scenario and export a structured JSON audit report
python vpp.py sim apps/my-app \
  --scenario simulator/scenarios/low_battery_and_interrupt.json \
  --stream-hz 5 --report /tmp/sim-report.json

# Launch an MCP app and invoke a tool directly
python vpp.py sim apps/my-assistant --call light_start --arguments '{"red":40,"green":160,"blue":255,"duration_ms":3000}'
```
