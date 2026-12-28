# Changelog

English | [中文](CHANGELOG.zh-CN.md)

## Unreleased

- `verify` checks live MCP contracts and can save a delivery summary. Automation errors use JSON. Native CI verifies automatic battery dashboard updates in Chromium.
- Added the cross-platform `python vpp.py` source launcher for coding agents. On Windows, Linux and macOS, `doctor` prepares dependencies and `verify` runs checks, bounded simulation, tests, packaging and validation.
- Added a Windows x64 offline bundle, browser workspace, `dev` and `build` commands, loopback simulator transport and portable packaging. See [Windows setup](docs/windows.md).
- Aligned HTTP service states with the device gateway. Combine Agent and Device components, search projects and inspect action history in the workspace. The debugger adds a quadruped model, a 3D obstacle map and event filters.
- Preview images and manual slide changes on the 854×480 landscape screen. Inspect logs, restart a simulation, run tests independently and locate built packages from the workspace.
- Device apps use device local time on supported hosts. Check daily totals and remove duplicate manual offsets when upgrading.
- Added `system.power_state.v1` for snapshots through `robot.data.get` and periodic updates through `robot.system.watch_power_saving()`. `robot.system.set_power_saving(enabled)` has separate permission. See the simulator and [examples](recipes/11-timezone-and-power/README.md).

## 1.0.0 (2026-12-07)

- Initial public release of **VBOT VPP Studio** for **VPP 1.0.0** (`vbot_app_sdk 1.0.0`, `runtime_profile: "python310-s100-v1"` / `"agent-content-v1"`; see [Compatibility Matrix](docs/compatibility.md) for supported robot system software versions).
- Included complete `vbot_app_sdk` Python source and zero-dependency `.vbot` packager/validator; published prebuilt `vbot_app_sdk-1.0.0-py3-none-any.whl` and 30 locked Linux x86_64 / Python 3.10 offline wheels in Release `v1.0.0` (mirrored to Tencent CNB).
- Added machine-readable `catalog/` (`capabilities.json` with per-capability `max_hz`, `recipe`, and `guide_section` routing, `actions.json` with 27 default preset names, `sdk-api-index.json`, `error-codes.json`, `runtime-packages.json`) and strict JSON `schemas/`.
- Added full protocol-faithful Python `simulator/mock_runtime/` (`MockVppHost`, `VirtualDeviceState`, `SimAppProcess`) and `simulator/fixtures/` supporting control, normalized joystick teleop (`robot.teleop.v1`), TTS, PCM, USB storage, file audio, screen image/GIF/slideshow, video, state/event/query/media streams (including read-only BEV occupancy grid `perception.bev_map.v1` and rectified depth `perception.depth.v1`), `max_hz` upper-bound `BAD_REQUEST` enforcement, and strict capability enforcement.
- Added token-efficient `vpp_dev.py lookup` CLI, static AST `max_hz` & capability leak checks (`vpp_dev.py check`), 6 Coding Agent skills, 4 starter templates (including S100 hardware VPU codec), 10 capability recipes, bilingual `CONTRIBUTING` maintenance standard, and full VPP 1.0.0 developer guide.
