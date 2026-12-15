---
name: vpp-app-verify
description: Verify a VPP 1.0.0 application end-to-end using static capability checks, local simulator/mock_runtime tests (including fault and event injection), .vbot packaging, and strict package validation.
---

# VPP App Verify

Run all four verification gates before reporting completion:

1. **Static pre-flight check** (catches missing capabilities, syntax errors, `max_hz` / HTTP path violations, Skill frontmatter mismatches, and `.vbot` 512 MiB / 1 GiB / 10,000-file budget issues):
   ```bash
   python3 tools/cli/vpp_dev.py check apps/<app_id>
   ```
2. **Local simulator functional test** (runs the unmodified app against `MockVppHost` with strict capability enforcement):
   - For MCP apps:
     ```bash
     python3 tools/cli/vpp_dev.py sim apps/<app_id> --call <tool_name> --arguments '{}'
     ```
   - For Device Web / Sensor / Media apps, write a focused `unittest` test using `simulator.mock_runtime.MockVppHost` and `SimAppProcess`, or run deterministic scenario replay with structured report:
     ```bash
     python3 tools/cli/vpp_dev.py sim apps/<app_id> --scenario simulator/scenarios/low_battery_and_interrupt.json --report /tmp/sim-report.json
     ```
     - Verify `host.audit.ready_called`, access LAN Web apps through `sim.gateway_url()` (`/apps/<app_id>/web/`), and confirm HTTP `GET /` returns `< 500`.
     - Inject virtual events (`host.device.set_battery(...)`, `emit_touch()`, `mount_usb(...)`, `preempt_audio_focus()`, `set_screen_covered(True)`, `preempt_teleop()`, `set_depth_calibration(None)`) and assert business reactions and cleanup (or launch `--ui` for interactive visual debugging).
3. **Package into `.vbot`**:
   ```bash
   python3 tools/cli/vpp_dev.py pack-app apps/<app_id> --output dist/<app_id>-1.0.0.vbot
   ```
4. **Validate the `.vbot` archive**:
   ```bash
   python3 tools/cli/vpp_dev.py validate dist/<app_id>-1.0.0.vbot
   ```
   Confirm `"ok": true` in output (including `.vbot` archive `<= 512 MiB` and unpacked payload `<= 1 GiB`) and record file size + `sha256sum`.
