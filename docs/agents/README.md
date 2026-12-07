# Using VBOT VPP Studio with Coding Agents

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

`vbot-vpp-studio` works out of the box with Codex, Claude Code, Cursor, OpenCode, and Antigravity:

| Agent Harness | Discovery Path | Entry File |
| --- | --- | --- |
| Codex / OpenCode / Antigravity | `.agents/skills/` -> `skills/` | `AGENTS.md` |
| Claude Code | `.claude/skills/` -> `skills/` | `CLAUDE.md` -> `AGENTS.md` |
| Cursor / Generic Coding Agents | `skills/` + `catalog/` | `AGENTS.md` |

## Recommended Agent Workflow

1. **Setup**: Ask the agent to inspect the local workstation (`vpp-workspace-setup`).
2. **Design & Lookup**: Describe your desired robot behavior; the agent runs `python3 tools/cli/vpp_dev.py lookup <topics...>` to fetch only the relevant capability limits, exact SDK signatures, and runnable recipes in one low-token call, then proposes the minimal app profile & capability list (`vpp-app-architect`).
3. **Build**: The agent scaffolds from `templates/` into `apps/<app_id>/` and combines verified patterns from `recipes/` (`vpp-app-builder`).
4. **Verify**: The agent runs `vpp_dev.py check`, tests the app against `simulator/mock_runtime`, and runs `pack-app` + `validate` (`vpp-app-verify`).
5. **Deploy**: On **`DEV` / `EDU`** robots, follow the generated `/opt/vita/vpp_cli` install & verification commands (`vpp-app-deploy`); **`MAX`** users install the `.vbot` package via the **Vbot mobile app** (device login is only available on `DEV` / `EDU`).
