# Compatibility Matrix

<p align="center">English | <a href="compatibility.zh-CN.md">中文</a></p>

The [Windows x64 bundle](windows.md) uses CPython 3.13 on the workstation. It targets the same VPP 1.0.0 profiles and archive format as the Unix tools. S100 native helpers require AArch64 ELF binaries.

## SDK & Robot System Software Compatibility

One VPP Python SDK version can remain compatible across multiple robot system software releases. When a new robot system version maintains compatibility with an existing SDK release, it is added directly to the table below:

| VPP Studio / SDK Version (`vbot_app_sdk`) | VPP Spec (`spec_version`) | Supported Robot System Software Versions | Runtime Profile (`runtime_profile`) | Packager Format |
| --- | --- | --- | --- | --- |
| **`v1.0.0`** (`1.0.0`) | `1.0.0` | **`V1.7.0`** | `python310-s100-v1` (Device) / `agent-content-v1` (Skill-only) | `.vbot` (VPP 1.0.0) |

### Device local time and power saving

These additions require a platform build that includes them. The version table alone does not guarantee support. Existing Device apps use device local time on their next start after the platform upgrade. Review manual offsets, scheduled jobs and daily totals. Named zones depend on the system time zone database. Power state supports snapshots through `robot.data.get` and subscriptions through `robot.system.watch_power_saving()`. Changing power mode requires separate permission. See [the example](../recipes/11-timezone-and-power/README.md).

## Product SKUs (`MAX` / `DEV` / `EDU`)

| Product SKU | Device SSH Login & `/opt/vita/vpp_cli` | VPP App Deployment Channel |
| --- | --- | --- |
| **`DEV`** | Supported | Device SSH + `/opt/vita/vpp_cli`, or Vbot mobile app |
| **`EDU`** | Supported | Device SSH + `/opt/vita/vpp_cli`, or Vbot mobile app |
| **`MAX`** | **Not supported** | **Vbot mobile app only** |

> Only **`DEV`** and **`EDU`** users are permitted to log in to the robot device and use `/opt/vita/vpp_cli`. **`MAX`** and other users can only install VPP applications via the **Vbot mobile app**.

## Resource Profiles (`limits.resource_profile`)

| Profile | Intended Workloads |
| --- | --- |
| `device-state-small-v1` | Lightweight status/event dashboards, low-bandwidth telemetry (not sized for 4 MiB/s JPEG capture) |
| `audio-small-v1` | TTS, PCM streaming, USB music/media players, actions/expression/ear-light interaction |
| `perception-small-v1` | Camera JPEG capture, H.265 video streams, BEV occupancy & depth streams, S100 hardware VPU decode, multi-sensor perception |
