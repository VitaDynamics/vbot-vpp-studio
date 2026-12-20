# Using VBOT VPP Studio with Coding Agents

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

## From URL to validated package

> Use https://github.com/VitaDynamics/vbot-vpp-studio to build a robot app that shows the battery level on a local network page. Simulate a change in battery level, check the page updates and deliver a validated .vbot.

Clone into a writable folder and read [AGENTS.md](../../AGENTS.md) and the relevant skills. Open `skills/` directly if symlinks are unavailable. Reuse existing projects.

Use the repository root on Windows, Linux and macOS. In the examples, use `python`, `python3` or Windows `py -3` for CPython 3.10–3.14. If only uv is available, use `uv run --no-project --python 3.13 vpp.py` in place of `python vpp.py`. In the Windows offline bundle use `.\vpp.exe`. Keep Device code compatible with Python 3.10.

If both Python and uv are missing, use `.\tools\bootstrap.ps1 doctor` in Windows PowerShell or `sh tools/bootstrap.sh doctor` on Linux and macOS. Keep that command prefix for subsequent steps. The first run needs network access to fetch and verify uv and install Python under `.vpp/`.

```sh
python vpp.py doctor
python vpp.py lookup http mcp --no-recipe --format json
python vpp.py new-app my-assistant --components agent device --agent-tool --lan-page
python vpp.py verify apps/my-assistant --call app_info --delivery-report dist/delivery.json
```

### Decide what to deliver

- Require exit zero and JSON `ok: true`. Automation failures provide `stage`, `code`, `message` and `hint` on stdout. For `APP_EXISTS`, reuse the existing app or choose another path. Help and successful Markdown lookups remain human-readable. Use `lookup --format json` in scripts.
- For internal MCP, `verify` runs `tools/list` before any requested call. A name, input or output schema mismatch stops packaging with `MCP_CONTRACT_MISMATCH`. Discovery never invokes a business tool. Use an explicit `--call` and appropriate arguments to exercise one.
- Read `delivery.verified` and `delivery.not_verified`, HTTP results, `tools_called`, `tools_not_called`, assertion totals and app test counts. Simulation leaves physical behavior unverified. Match the filename, byte count and SHA-256 under `artifact` to the local file at the top-level `output` path.
- `--delivery-report` saves just this summary outside the project, including for Agent-only apps. A separate `--report` records simulator observations for Device apps. Use distinct JSON paths for both reports and scenario input. A failed run may leave older files. Review filenames and permissions before sharing. Keep raw tool responses, detailed events and console output local.
- Run `python vpp.py verify examples/battery-board` to reproduce the [battery dashboard](../../examples/battery-board/) gateway test. Native CI also checks that an open Chromium page tracks the simulated battery level.

- First `doctor` creates a separate environment by platform and Python version under `.vpp/`, downloads verified wheels and probes IPC, image transfer, packaging and validation. Existing `.venv` directories are preserved. See [setup](../../skills/vpp-workspace-setup/SKILL.md) for offline use and troubleshooting.
- Look up capabilities, [choose components](../../skills/vpp-app-architect/SKILL.md) and [implement the app](../../skills/vpp-app-builder/SKILL.md). The example creates a starter. For the battery dashboard, add a test that changes simulated battery levels and asserts the displayed data via the gateway.
- Use [verify](../../skills/vpp-app-verify/SKILL.md) before delivery. Read one JSON result on stdout and setup and test logs on stderr. Fix the reported `stage` and `message` and retry. Store the audit and package separately in `dist/`. Tests and simulation execute local code, so only run trusted projects.
- Use the [deployment guide](../../skills/vpp-app-deploy/SKILL.md) for DEV, EDU and MAX when the user requests installation.

## Before delivery

- For missing dependencies in a source checkout, run `python vpp.py doctor --repair` to reinstall packages in the managed environment. Extract a fresh copy for a damaged offline bundle.
- Preview the files with `python vpp.py check apps/my-assistant --files`. Checking, packing and validation all reject common local configuration, key and log filenames. Inspect code and assets for sensitive values that filenames cannot identify.
- Review `required_capabilities` and `optional_capabilities` in the result. On failure inspect `stage` and `code`. Choose distinct paths for `OUTPUT_CONFLICT`. Check behavior and expectations for `SCENARIO_ASSERTION_FAILED`. See [scenario assertions and reporting](../../simulator/README.md).
- Share only the validated package and the necessary summary. Review local paths, tool responses, detailed reports and process logs before sharing them.

## Agent entry points

| Agent Harness | Discovery Path | Entry File |
| --- | --- | --- |
| Codex / OpenCode / Antigravity | `.agents/skills/` -> `skills/` | `AGENTS.md` |
| Claude Code | `.claude/skills/` -> `skills/` | `CLAUDE.md` -> `AGENTS.md` |
| Cursor / Generic Coding Agents | `skills/` + `catalog/` | `AGENTS.md` |
