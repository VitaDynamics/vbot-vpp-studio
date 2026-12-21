# VBOT VPP Studio

<p align="center">English | <a href="README.zh-CN.md">Simplified Chinese</a></p>

**An agent-native studio for designing, simulating, testing, and packaging VPP 1.0.0 robot applications.**

**[Download for Windows x64 (v1.1.1 · ZIP)](https://github.com/VitaDynamics/vbot-vpp-studio/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip)** · [Mirror in mainland China](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip) · [Release notes and checksum](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.1.1)

[Developer Guide](docs/guides/vpp-sdk-developer-guide.md) · [Tutorials](docs/tutorials/README.md) · [Examples](examples/README.md) · [Agent Quickstart](docs/agents/README.md) · [Local Simulator](simulator/README.md) · [Compatibility](docs/compatibility.md) · [SDK Setup](sdk/README.md) · [Contributing Standard](CONTRIBUTING.md) · [CNB Mirror (Mainland China)](https://cnb.cool/Vbot/vbot-vpp-studio)

## Give a coding agent the repository URL and a task

> Use https://github.com/VitaDynamics/vbot-vpp-studio to build a robot app that shows the battery level on a local network page. Simulate a change in battery level, check the page updates and deliver a validated .vbot.

An agent with terminal and file access can clone this repository and follow [AGENTS.md](AGENTS.md) to implement, simulate and package the app headlessly. The [CNB mirror](https://cnb.cool/Vbot/vbot-vpp-studio) works with the same instructions. With only a URL, the agent can check the environment and ask what to build.

## Start on Windows with a double-click

The offline bundle includes Python and the simulator dependencies. You do not need WSL2, Docker, Git or administrator access.

1. Download `vbot-vpp-studio-windows-x64.zip` above. Right-click it, choose **Extract All**, and select a writable local folder. Keep the `runtime` folder in place. GitHub’s automatic `Source code` downloads omit the runtime.
2. Open the extracted `vbot-vpp-studio` folder and double-click **VPP Studio.exe**. Keep the console open while you use Studio in your browser. Studio opens in English by default. Use the language menu at the top to switch to Simplified Chinese.
3. Select **Diagnostics**, then create an app. Select Device to run a simulation, Agent to write conversation skills, or both. Choose **Build and validate** and install the `.vbot` file from `dist` using the Vbot mobile app.

[Windows setup and troubleshooting](docs/windows.md) · [Simulator debugger](simulator/web_preview/README.md)

## Run from source on Windows, Linux or macOS

Use the repository root on Windows, Linux and macOS. In the examples, use `python`, `python3` or Windows `py -3` for CPython 3.10–3.14. If only uv is available, use `uv run --no-project --python 3.13 vpp.py` in place of `python vpp.py`. In the Windows offline bundle use `.\vpp.exe`. Keep Device code compatible with Python 3.10.

If both Python and uv are missing, use `.\tools\bootstrap.ps1 doctor` in Windows PowerShell or `sh tools/bootstrap.sh doctor` on Linux and macOS. Keep that command prefix for subsequent steps. The first run needs network access to fetch and verify uv and install Python under `.vpp/`.

This example exercises a LAN page and an Agent tool together. For an existing project, skip creation and change or omit `--call app_info` to match its contract.

```sh
python vpp.py doctor
python vpp.py lookup http mcp --no-recipe --format json
python vpp.py new-app my-assistant --components agent device --agent-tool --lan-page
python vpp.py verify apps/my-assistant --call app_info --delivery-report dist/delivery.json
```

`verify` checks MCP tool names and input/output schemas automatically. Only an explicit `--call` invokes a tool. Review `delivery` for verified behavior, gaps and archive details. On failure use `stage`, `code` and `hint` and withhold old artifacts.

The first `doctor` installs [hash-locked dependencies](sdk/requirements-studio.lock) in a reusable `.vpp/` environment using uv or Python venv and pip. No activation, separate SDK download, browser or WSL required. See the [agent guide](docs/agents/README.md) for offline setup and recovery.

- Choose `--components agent` for conversation skills, `--components device` for on-robot programs, or both. Add `--agent-tool` and `--lan-page` only as needed.
- `verify` checks the source, runs bounded simulation and available tests, packs and validates. The JSON `output` gives the path to `dist/my-assistant-1.0.0.vbot`. Agent-only projects have no Device process, so simulation is marked skipped. Add tests to assert the requested behavior.
- For interactive debugging use `python vpp.py dev apps/my-assistant`.

## Product SKUs & App Installation Methods

Vbot robots are offered in three product SKUs: **`MAX`**, **`DEV`**, and **`EDU`**. Device login and deployment permissions differ by SKU:

| Product SKU | Device SSH Login & `/opt/vita/vpp_cli` | VPP App (`.vbot`) Installation Method |
| --- | --- | --- |
| **`DEV`** | Supported | SSH + `/opt/vita/vpp_cli` (or Vbot mobile app) |
| **`EDU`** | Supported | SSH + `/opt/vita/vpp_cli` (or Vbot mobile app) |
| **`MAX`** | **Not supported** | **Vbot mobile app only** |

> **Important**: Only **`DEV`** and **`EDU`** users can log in to the robot device and operate `/opt/vita/vpp_cli` directly. **`MAX`** (and all other non-`DEV`/`EDU`) users cannot log in to the device and can only install and manage VPP applications via the **Vbot mobile app**.
