# VBOT VPP Studio

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

**An agent-native studio for designing, simulating, testing, and packaging VPP 1.0.0 robot applications.**

[Developer Guide](docs/guides/vpp-sdk-developer-guide.md) · [Tutorials](docs/tutorials/README.md) · [Examples](examples/README.md) · [Agent Quickstart](docs/agents/README.md) · [Local Simulator](simulator/README.md) · [Compatibility](docs/compatibility.md) · [SDK Setup](sdk/README.md) · [Contributing Standard](CONTRIBUTING.md) · [CNB Mirror (Mainland China)](https://cnb.cool/Vbot/vbot-vpp-studio)

VBOT VPP Studio equips both developers and Coding Agents (Codex, Claude Code, Cursor, OpenCode, Antigravity) with everything needed to go from a natural-language idea to a validated `.vbot` application package for **VPP 1.0.0** (`vbot_app_sdk 1.0.0`; see [Compatibility Matrix](docs/compatibility.md) for supported robot system versions):

- **SDK Source & Release Offline Bundles (`sdk/` + Releases)**: Complete VPP 1.0.0 `vbot_app_sdk` source and locked `sdk/requirements-dev.lock` in Git, with prebuilt `vbot_app_sdk-1.0.0-py3-none-any.whl` and all 30 Linux x86_64 / Python 3.10 offline wheels published in [GitHub Releases (`v1.0.0`)](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0) and mirrored on [Tencent CNB](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0).
- **Machine-Readable Truth Sources (`catalog/`, `schemas/`)**: Exact VPP 1.0.0 capabilities, prerequisites, rate limits, `vbot_app_sdk` API signatures, and JSON Schemas so Coding Agents never hallucinate APIs.
- **Task-Oriented Agent Skills (`skills/`)**: End-to-end workflows discovered automatically via `.agents/skills/` and `.claude/skills/`.
- **Protocol-Faithful Local Simulator (`simulator/mock_runtime/`, `simulator/fixtures/`)**: Run unmodified VPP apps locally without a physical robot, complete with capability enforcement, virtual USB storage, binary PCM/media streams, standard test media fixtures, and sensor/event/fault injection.
- **Zero-Dependency Packager & Checker (`tools/`)**: Static capability leak checks, `.vbot` packaging, and strict validation using pure Python 3.10+ stdlib.
- **Starter Templates, Recipes & Showcase Examples (`templates/`, `recipes/`, `examples/`)**: Production-ready scaffolds plus complete hands-on tutorials—try the [10-Minute OpenAI Skydive Embodied Cockpit Tutorial](docs/tutorials/skydive-teleop-cockpit.md) ([`examples/skydive-cockpit`](examples/skydive-cockpit/)).

## Quick Start with a Coding Agent

Clone the repository and open it in your preferred Coding Agent, then describe what you want to build:

> Build a VPP app that monitors robot battery level, displays a status page on LAN HTTP, and triggers a gentle breathing ear light + TTS reminder when SOC drops below 20%. Verify it in the local simulator and pack a validated `.vbot` package.

## Offline Environment Setup (Python 3.10, via Release `v1.0.0`)

Packaging (`pack-app` / `validate`) and static checks (`check`) require only Python 3.10+ stdlib. To run MCP / LAN HTTP apps in `simulator/mock_runtime` or execute the full test suite offline, download the binary bundles from [Release `v1.0.0`](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0) (see [`sdk/README.md`](sdk/README.md) for both GitHub and Mainland China CNB mirror commands):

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

## Quick Start via CLI

```bash
# 1. Inspect environment & look up any capability/SDK API + recipe in one call
python3 tools/cli/vpp_dev.py doctor
python3 tools/cli/vpp_dev.py lookup bev depth ear_light

# 2. Scaffold a new app from a template
python3 tools/cli/vpp_dev.py new-app my-assistant --template agent-mcp-app

# 3. Static capability & contract check
python3 tools/cli/vpp_dev.py check apps/my-assistant

# 4. Run locally in the simulator & invoke an MCP tool
python3 tools/cli/vpp_dev.py sim apps/my-assistant --call app_info --arguments '{}'

# 5. Pack & validate .vbot
python3 tools/cli/vpp_dev.py pack-app apps/my-assistant --output dist/my-assistant-1.0.0.vbot
python3 tools/cli/vpp_dev.py validate dist/my-assistant-1.0.0.vbot
```

## Product SKUs & App Installation Methods

Vbot robots are offered in three product SKUs: **`MAX`**, **`DEV`**, and **`EDU`**. Device login and deployment permissions differ by SKU:

| Product SKU | Device SSH Login & `/opt/vita/vpp_cli` | VPP App (`.vbot`) Installation Method |
| --- | --- | --- |
| **`DEV`** | Supported | SSH + `/opt/vita/vpp_cli` (or Vbot mobile app) |
| **`EDU`** | Supported | SSH + `/opt/vita/vpp_cli` (or Vbot mobile app) |
| **`MAX`** | **Not supported** | **Vbot mobile app only** |

> **Important**: Only **`DEV`** and **`EDU`** users can log in to the robot device and operate `/opt/vita/vpp_cli` directly. **`MAX`** (and all other non-`DEV`/`EDU`) users cannot log in to the device and can only install and manage VPP applications via the **Vbot mobile app**.
