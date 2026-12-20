---
name: vpp-app-deploy
description: Guide safe deployment of a validated .vbot package on VPP 1.0.0 compatible robots (see docs/compatibility.md), distinguishing DEV/EDU device login with /opt/vita/vpp_cli from MAX installation via the Vbot mobile app.
---

# VPP App Deploy

Use the launcher selected in `vpp-workspace-setup` for all `python vpp.py` commands. Keep Device code compatible with Python 3.10.

Only deploy archives that passed `vpp.py validate`.

## Product SKU Prerequisite (`MAX` / `DEV` / `EDU`)

- **`DEV` and `EDU` only**: Only users with **`DEV`** or **`EDU`** robot SKUs can log in to the device via SSH and run `/opt/vita/vpp_cli`.
- **`MAX` (and all other users)**: Device login and `vpp_cli` are **not supported**. Inform the user to install and manage the validated `.vbot` VPP application exclusively through the **Vbot mobile app**, and do not instruct them to SSH into the robot.

## Device CLI Deployment (`DEV` / `EDU` Only)

1. **Transfer to device** (never hardcode device IPs or disable SSH host key checks):
   ```bash
   export ROBOT_HOST="<your-robot-address>"
   ssh vbot@"$ROBOT_HOST" 'mkdir -p /userdata/vbot/vpp-packages'
   scp dist/<app_id>-<version>.vbot vbot@"$ROBOT_HOST":/userdata/vbot/vpp-packages/
   ```
2. **Validate, install, and run on device**:
   ```bash
   /opt/vita/vpp_cli validate /userdata/vbot/vpp-packages/<app_id>-<version>.vbot
   /opt/vita/vpp_cli install /userdata/vbot/vpp-packages/<app_id>-<version>.vbot
   /opt/vita/vpp_cli run <app_id>
   /opt/vita/vpp_cli status <app_id>
   /opt/vita/vpp_cli logs <app_id>
   ```
3. **Verify runtime behavior**:
   - MCP tools: `/opt/vita/vpp_cli call <app_id> <tool_name> --arguments '{}'` (check both top-level `ok` and `result.isError`).
   - LAN HTTP Web UI: open `http://<device-lan-ip>:9080/apps/<app_id>/web/` (standard service name `web`).
4. **Lifecycle & upgrade limitations**:
   - Installation does not auto-start; `vpp_cli run` persists user run intent across reboots until `vpp_cli stop`.
   - **No lossless upgrade / no data retention across reinstalls**: VPP 1.0.0 does **not** support in-place lossless upgrades. Upgrading does **not** preserve private `/data`, and uninstalling + reinstalling cannot restore previous `/data` (every `install` starts with a fresh empty `/data` directory). Always remind the user to back up or export important data before updating.
   - To update an existing `app_id`, bump `manifest.version`, stop and uninstall the old version first, then install and run the new `.vbot`.
