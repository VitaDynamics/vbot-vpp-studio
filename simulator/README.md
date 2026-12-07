# VPP Local Simulator (`simulator/mock_runtime`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Run and test **unmodified** VPP 1.0.0 applications locally on your workstation without a physical robot.

## Core Capabilities (Phase 1 Complete)

1. **Protocol-Faithful Host Emulation (`MockVppHost`)**:
   - Full control channel (`runtime.ready`, `service_state`, `capabilities`, `actions`, `expression`, `ear_light`, `motion`, `teleop`, `tts.speak`, `watch_input`, `cancel_task`).
   - Normalized joystick teleop (`robot.teleop.v1`: posture admission, deadzone, rate limiting, body-motion mutual exclusion, and manual preemption via `host.device.preempt_teleop()`).
   - Binary PCM audio streaming and audio focus arbitration (`AudioFocusState`, `watch_focus`).
   - Virtual read-only USB storage (mount any local directory) and platform audio file playback (`FilePlayback`, volume, seamless continuation).
   - Screen still image / GIF / slideshow / transitions (including `SCM_RIGHTS` file-descriptor byte uploads) and local video playback (`VideoPlayback`).
   - Device data & binary media streams (7 state readers, 4 event streams, motor firmware & camera calibration queries, stereo JPEG capture with 1 Hz rate limiting, H.265 stream, BEV occupancy grid `perception.bev_map.v1`, rectified 16UC1 depth `perception.depth.v1` with nullable calibration degradation, microphone PCM, remote ADPCM) plus per-capability `max_hz` upper-bound `BAD_REQUEST` enforcement.
   - **Strict capability enforcement by default**: calling any API whose capability is missing from `manifest.json` raises `CAPABILITY_NOT_DECLARED`.
2. **Zero-Modification App Runner (`SimAppProcess` / `vpp_dev.py sim`)**:
   - Automatically injects the simulated runtime environment so real apps call `Runtime.from_env()` unchanged.
   - Detects LAN HTTP port and internal MCP readiness automatically, and supports one-shot CLI MCP tool invocations with structured JSON output.
3. **Scriptable Event & Fault Injection (`host.device`)**:
   - Update battery, odometry, motion, geolocation, UWB, and 2D detection snapshots;
   - Inject touch, remote button, speech wake/ASR, and pose events;
   - Simulate USB hot-plug, input interrupts, audio focus preemption, and screen coverage.

## Environment Setup (Offline Install via Release `v1.0.0`)

Before running MCP / LAN Web apps locally, download the offline dependency bundle and SDK wheel from [GitHub Release `v1.0.0`](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0) or the [Tencent CNB Mirror](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0) (Linux x86_64 / Python 3.10; see [`sdk/README.md`](../sdk/README.md)):

```bash
mkdir -p sdk/dist sdk/wheels
gh release download v1.0.0 -R VitaDynamics/vbot-vpp-studio -D sdk/dist \
  -p 'vbot_app_sdk-1.0.0-py3-none-any.whl' \
  -p 'vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz' \
  -p 'SHA256SUMS.txt'
(cd sdk/dist && sha256sum -c SHA256SUMS.txt)
tar -xzf sdk/dist/vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz -C sdk/wheels

python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links ./sdk/wheels --require-hashes -r ./sdk/requirements-dev.lock
python -m pip install --no-index --no-deps ./sdk/dist/vbot_app_sdk-1.0.0-py3-none-any.whl
```

## Directory Layout

- `simulator/mock_runtime/host.py`: Protocol-faithful `MockVppHost` covering control, PCM, FD image upload, data/media streams, and capability gating.
- `simulator/mock_runtime/state.py`: Virtual robot state machine `VirtualDeviceState` for sensor snapshots, task lifecycle, events, and fault injection.
- `simulator/mock_runtime/runner.py` / `__main__.py`: `SimAppProcess` and CLI entry point for launching unmodified VPP apps.
- `simulator/fixtures/`: Standard test fixtures (`sample_16k_mono.wav`, `sample_image.jpg`, `sample_anim.gif`) ready to mount via `--usb-dir`.

## Quick Usage

```bash
# Run a LAN Web or MCP app with the built-in fixtures mounted as virtual USB (Ctrl+C to stop)
python tools/cli/vpp_dev.py sim apps/my-app --usb-dir ./simulator/fixtures

# Launch an MCP app and invoke a tool directly
python tools/cli/vpp_dev.py sim apps/my-assistant --call light_start --arguments '{"red":40,"green":160,"blue":255,"duration_ms":3000}'
```

## Roadmap (Phase 2)

- `simulator/web_preview/`: Browser visual debugger (live 480×854 screen preview, RGB ear-light visualizer, TTS subtitles, virtual controls, and event timeline).
- Extended `simulator/fixtures/`: Replayable multi-sensor trajectories and H.265 test bitstreams.
