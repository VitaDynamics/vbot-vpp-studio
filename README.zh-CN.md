# VBOT VPP Studio

<p align="center"><a href="README.md">English</a> | 中文</p>

**面向任意 Coding Agent 与开发者的 VPP 1.0.0 机器人应用开发、仿真与打包工坊。**

[SDK 完整开发指南](docs/guides/vpp-sdk-developer-guide.md) · [实战教程](docs/tutorials/README.zh-CN.md) · [官方示例](examples/README.zh-CN.md) · [Coding Agent 使用指引](docs/agents/README.zh-CN.md) · [本地仿真器说明](simulator/README.zh-CN.md) · [版本兼容矩阵](docs/compatibility.zh-CN.md) · [SDK 离线安装说明](sdk/README.zh-CN.md) · [能力与文档维护规范](CONTRIBUTING.zh-CN.md) · [腾讯 CNB 国内镜像](https://cnb.cool/Vbot/vbot-vpp-studio)

`vbot-vpp-studio` 面向 **VPP 1.0.0**（`vbot_app_sdk 1.0.0`，支持的机器人系统软件版本见[版本兼容矩阵](docs/compatibility.zh-CN.md)），提供从需求设计、编码实现、本地仿真验证到 `.vbot` 打包校验的全链路工具与 Agent 工作流：

- **SDK 源码与 Release 离线依赖包（`sdk/` + Releases）**：仓库内提供完整 VPP 1.0.0 `vbot_app_sdk` 源码与 `sdk/requirements-dev.lock` 哈希锁定文件；预构建 `vbot_app_sdk-1.0.0-py3-none-any.whl` 与全部 30 个 Linux x86_64 / Python 3.10 离线依赖统一发布在 [GitHub Releases (`v1.0.0`)](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0) 与 [腾讯 CNB 镜像](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0)，保持 Git 仓库轻量。
- **机器可读事实源（`catalog/`、`schemas/`）**：全量能力目录、前置依赖、速率上限、SDK 精确签名索引与 JSON Schema，防止 Coding Agent 猜测或编造接口。
- **Agent 任务工作流（`skills/`）**：自动适配 Codex / Claude Code / Cursor / Antigravity（通过 `.agents/skills` 与 `.claude/skills` 软链）。
- **协议级本地仿真器（`simulator/mock_runtime/`、`simulator/fixtures/`）**：无需真机即可在开发机原生运行未经修改的 VPP 应用，内置标准测试素材，支持全量控制/媒体/U 盘/传感器/事件流与能力门禁校验。
- **零依赖打包与静态检查器（`tools/`）**：纯 Python 3.10+ 标准库即可执行 `check`、`pack-app` 与 `validate`。
- **官方模板、能力配方与实战示例（`templates/`、`recipes/`、`examples/`）**：覆盖纯 Device Web、Device+Agent MCP、纯 Skill 内容包、S100 硬件 VPU 编解码应用与完整实战教程——推荐体验 [10 分钟接入 OpenAI Skydive 具身驾驶舱实战教程](docs/tutorials/skydive-teleop-cockpit.zh-CN.md)（[`examples/skydive-cockpit`](examples/skydive-cockpit/)）。

## 用 Coding Agent 一句话开发 VPP 应用

在 Codex、Claude Code、Cursor 或 Antigravity 中打开本仓库，直接输入你的需求，例如：

> 帮我开发一个 VPP 应用：在局域网网页上实时展示机器人电量和姿态状态，支持浏览 U 盘音乐和图片并在机器人屏幕上轮播；在本地模拟器跑通测试后，打包并校验生成 `.vbot` 安装包。

## 离线开发环境初始化（Python 3.10，通过 Release `v1.0.0`）

仅执行静态检查与打包校验（`check` / `pack-app` / `validate`）只需 Python 3.10+ 标准库；如需在本地仿真器中运行 MCP / LAN HTTP 应用或执行全量测试套件，请从 [腾讯 CNB 镜像](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0) 或 [GitHub Release `v1.0.0`](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0) 下载离线安装包并安装（详见 [`sdk/README.zh-CN.md`](sdk/README.zh-CN.md)）：

```bash
mkdir -p sdk/dist sdk/wheels
for f in vbot_app_sdk-1.0.0-py3-none-any.whl vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz SHA256SUMS.txt; do
  curl -fSL "https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.0.0/${f}" -o "sdk/dist/${f}"
done
(cd sdk/dist && sha256sum -c SHA256SUMS.txt)
tar -xzf sdk/dist/vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz -C sdk/wheels

python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links ./sdk/wheels --require-hashes -r ./sdk/requirements-dev.lock
python -m pip install --no-index --no-deps ./sdk/dist/vbot_app_sdk-1.0.0-py3-none-any.whl
```

## 命令行快速上手

```bash
# 1. 环境自检与单命令精准查接口/能力上限/范例代码
python3 tools/cli/vpp_dev.py doctor
python3 tools/cli/vpp_dev.py lookup bev depth ear_light

# 2. 基于模板初始化应用（可选: agent-mcp-app | device-web-app | skill-only-app | vpu-codec-app）
python3 tools/cli/vpp_dev.py new-app my-assistant --template agent-mcp-app

# 3. 静态门禁检查（清单、依赖、Capability 漏配、Skill 与 MCP 契约）
python3 tools/cli/vpp_dev.py check apps/my-assistant

# 4. 在本地模拟器运行应用并调用一个 MCP 工具验证
python3 tools/cli/vpp_dev.py sim apps/my-assistant --call app_info --arguments '{}'

# 5. 打包并校验 .vbot
python3 tools/cli/vpp_dev.py pack-app apps/my-assistant --output dist/my-assistant-1.0.0.vbot
python3 tools/cli/vpp_dev.py validate dist/my-assistant-1.0.0.vbot
```

## 产品版本（SKU）与安装方式说明

产品包含 **`MAX`**、**`DEV`**、**`EDU`** 三种型号，不同型号的设备登录权限与 VPP 应用安装方式如下：

| 产品 SKU | 是否支持登录设备并使用 `/opt/vita/vpp_cli` | VPP 应用（`.vbot`）安装方式 |
| --- | --- | --- |
| **`DEV`** | 支持 | 支持登录设备通过 `/opt/vita/vpp_cli` 安装调试（或通过 Vbot 手机 App 安装） |
| **`EDU`** | 支持 | 支持登录设备通过 `/opt/vita/vpp_cli` 安装调试（或通过 Vbot 手机 App 安装） |
| **`MAX`** | **不支持** | **仅支持通过 Vbot 手机 App 安装与管理** |

> **重要说明**：**仅 `DEV` 与 `EDU` 两类设备的用户**可以登录机器人设备并使用 `/opt/vita/vpp_cli` 工具进行本地安装、启动与调试；**`MAX` 及其他非 `DEV`/`EDU` 型号的用户**不支持登录设备，仅可通过 **Vbot 手机 App** 安装和使用 VPP 应用。
