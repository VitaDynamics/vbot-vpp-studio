---
name: vpp-app-verify
description: Verify a VPP app with behavior tests, bounded local simulation, packaging and archive validation, and report exactly what passed.
---

# VPP App Verify

Use the same launcher as `doctor` in `vpp-workspace-setup`. Run from the repository root. Simulation and tests execute local code with the user's privileges.

1. Add focused `unittest` cases under `apps/<app_id>/tests/test_*.py` for the requested behavior. Use `simulator.mock_runtime.SimAppProcess` or `MockVppHost`, inject sensor changes, interruptions and faults, and assert outcomes and cleanup. For LAN pages exercise the gateway with `sim.gateway_url("web")` and relative links. A successful startup alone cannot prove the feature.
2. Review the payload with `python vpp.py check apps/<app_id> --files`. Remove private files and inspect embedded configuration values. Simulation and tests use temporary copies with normal user privileges. Run `python vpp.py verify apps/<app_id>`. This runs static checks, bounded Device simulation with strict capabilities and LAN gateway GET checks, app tests when available, packing and archive validation. The default observation is one second. It opens no UI.
   - Internal MCP apps must pass automatic `tools/list` comparison of names, input schemas and output schemas. Fix `MCP_CONTRACT_MISMATCH` before delivery. Discovery does not run tools.
   - Exercise a real tool with `--call app_info` only if declared, or substitute an appropriate name and JSON `--arguments`. Check the actual returned values. Tool errors block packaging.
   - For a Device app, optionally add `--scenario simulator/scenarios/low_battery_and_interrupt.json --duration 2 --report dist/audit.json`. Include timed `assert` steps for expected behavior. An assertion such as `{"at_ms":1500,"action":"assert","params":{"counts":{"speeches":1}}}` checks the cumulative number of TTS requests. Use [the simulator guide](../../simulator/README.md) for other fields. Keep scenario, report and archive paths distinct. Share only the default summary. Use `--detailed-report` only on explicit request because speech and events may be private. Local output including `--call` responses and test logs may also contain sensitive values.
   - Agent-only content has no Device process. Check the Skill and manifest and expect `simulation.status` to be `skipped`. Native S100 helpers require hardware. After providing the required binaries, use `build` for package-only verification and disclose the untested runtime.
3. Read one JSON result from stdout. On nonzero exit, inspect `code`, `stage`, `message`, errors and stderr. Fix and rerun. Use `check`, `sim --duration 2`, `test-app`, `pack-app` and `validate` separately for diagnosis. Never hand off a stale artifact after failure.
4. Require exit zero and `ok: true`. Report sources, simulated behavior, test coverage or gaps, `output`, `bytes` and `sha256`. Distinguish simulation and physical acceptance. Only deploy by explicit request.

4. Read `delivery.verified`, `not_verified`, `tools_called`, `tools_not_called`, `assertions_passed`, `test_counts` and `artifact`. Save the summary with `--delivery-report dist/delivery.json` when useful. Keep it separate from the simulation audit. Inspect permissions and filenames before sharing. On failure use the JSON `hint`, rerun and verify the new archive hash.
