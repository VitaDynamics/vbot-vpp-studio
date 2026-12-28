# 版本兼容矩阵

<p align="center"><a href="compatibility.md">English</a> | 中文</p>

[Windows x64 离线包](windows.zh-CN.md) 在开发机使用 CPython 3.13，目标运行环境档案和安装包格式仍为 VPP 1.0.0。S100 原生辅助程序需要 AArch64 ELF 文件。

## SDK 与机器人系统软件版本兼容表

同一版本的 VPP Python SDK 可兼容多个机器人系统软件大版本。后续新发布的系统软件版本若保持 SDK 接口兼容，仅需在下表中补充支持的系统版本号即可：

| VPP Studio / SDK 版本（`vbot_app_sdk`） | VPP 规范（`spec_version`） | 支持的机器人系统软件版本 | 运行环境档案（`runtime_profile`） | 安装包格式 |
| --- | --- | --- | --- | --- |
| **`v1.0.0`**（`1.0.0`） | `1.0.0` | **`V1.7.0`** | `python310-s100-v1`（Device 应用）/ `agent-content-v1`（纯 Skill 包） | `.vbot`（VPP 1.0.0） |

### 设备本地时间与低功耗

这些新增功能需要设备平台提供相应支持，不能仅凭上表中的版本号判断。升级后，已有 Device 应用下次启动时默认使用设备本地时间。请检查手动时差、定时任务和按日统计。城市时区取决于系统时区库。低功耗状态支持通用快照和周期订阅，切换模式需要独立权限，见[使用示例](../recipes/11-timezone-and-power/README.zh-CN.md)。

## 产品型号支持（`MAX` / `DEV` / `EDU`）

| 产品 SKU | 是否支持登录设备与 `/opt/vita/vpp_cli` | VPP 应用安装方式 |
| --- | --- | --- |
| **`DEV`** | 支持 | 登录设备使用 `/opt/vita/vpp_cli` 安装调试，或通过 Vbot 手机 App 安装 |
| **`EDU`** | 支持 | 登录设备使用 `/opt/vita/vpp_cli` 安装调试，或通过 Vbot 手机 App 安装 |
| **`MAX`** | **不支持** | **仅支持通过 Vbot 手机 App 安装** |

> **仅 `DEV` 与 `EDU` 两种型号的用户**可以登录设备并使用 `/opt/vita/vpp_cli` 工具进行操作；**`MAX` 及其他用户**无法登录设备，只能通过 **Vbot 手机 App** 安装和使用 VPP 应用。

## 资源配额档位（`limits.resource_profile`）

| 档位名称 | 适用业务场景 |
| --- | --- |
| `device-state-small-v1` | 轻量级状态/事件监控面板、低带宽遥测（不适用于 4 MiB/s 级 JPEG 抓拍） |
| `audio-small-v1` | TTS 播报、PCM 推流、U 盘音乐/媒体播放器、动作/表情/耳灯交互 |
| `perception-small-v1` | 相机 JPEG 抓拍、H.265 视频流、BEV 栅格与校正深度流、S100 硬件 VPU 解码、多传感器感知应用 |
