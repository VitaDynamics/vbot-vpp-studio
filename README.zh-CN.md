# VBOT VPP Studio

<p align="center"><a href="README.md">English</a> | 中文</p>

**面向任意 Coding Agent 与开发者的 VPP 1.0.0 机器人应用开发、仿真与打包工坊。**

**[下载 Windows x64 离线版 (v1.1.1 · ZIP)](https://github.com/VitaDynamics/vbot-vpp-studio/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip)** · [国内镜像下载](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip) · [版本说明与校验文件](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.1.1)

[SDK 完整开发指南](docs/guides/vpp-sdk-developer-guide.md) · [实战教程](docs/tutorials/README.zh-CN.md) · [官方示例](examples/README.zh-CN.md) · [Coding Agent 使用指引](docs/agents/README.zh-CN.md) · [本地仿真器说明](simulator/README.zh-CN.md) · [版本兼容矩阵](docs/compatibility.zh-CN.md) · [SDK 离线安装说明](sdk/README.zh-CN.md) · [能力与文档维护规范](CONTRIBUTING.zh-CN.md) · [腾讯 CNB 国内镜像](https://cnb.cool/Vbot/vbot-vpp-studio)

## 把仓库链接和需求发给 Coding Agent

> 用 https://github.com/VitaDynamics/vbot-vpp-studio 给我做一个机器人电量看板，手机在局域网内能打开。请在本地仿真里改变电量，确认页面数据随之更新，再交付校验通过的 .vbot。

具备终端和文件读写能力的 Agent 可以直接克隆仓库，按 [AGENTS.md](AGENTS.md) 完成开发、无界面仿真和打包。国内可将链接换成 [腾讯 CNB 镜像](https://cnb.cool/Vbot/vbot-vpp-studio)。只提供链接时，Agent 先自检环境，等你说明要做的应用。

## 在 Windows 上双击启动

离线版已内置 Python 和仿真依赖，无需安装 WSL2、Docker 或 Git，也无需管理员权限。

1. 下载上方的 `vbot-vpp-studio-windows-x64.zip`，右键选择「全部解压」，将文件放到可写的本地目录。保留 `runtime` 文件夹。GitHub 自动生成的 `Source code` 压缩包不含运行环境。
2. 打开解压后的 `vbot-vpp-studio` 文件夹，双击 **VPP Studio.exe**。保持控制台窗口开启，浏览器会打开本地工作区。首次启动默认显示英文，在顶部的 **English** 下拉菜单中选择「简体中文」即可切换。
3. 点击「环境诊断」，然后创建应用。选择 Device 可启动仿真，选择 Agent 可编写对话技能，也可以同时选择两者。点击「打包校验」后，在 `dist` 中找到 `.vbot` 文件，通过 Vbot 手机 App 安装到机器人。

[Windows 使用与排查指南](docs/windows.zh-CN.md) · [仿真调试台](simulator/web_preview/README.zh-CN.md)

## 从源码运行（Windows、Linux、macOS）

Windows、Linux、macOS 都在仓库根目录运行。示例中的 `python` 可换成 `python3` 或 Windows 的 `py -3`，使用 CPython 3.10–3.14。只有 uv 时，将 `python vpp.py` 换成 `uv run --no-project --python 3.13 vpp.py`。Windows 离线包使用 `.\vpp.exe`。Device 代码保持兼容 Python 3.10。

没有 Python 和 uv 时，用 Windows PowerShell 的 `.\tools\bootstrap.ps1 doctor` 或 Linux、macOS 的 `sh tools/bootstrap.sh doctor`。后续命令沿用相同前缀。首次需要联网，脚本校验 uv 并将工具和 Python 安装到仓库的 `.vpp/`。

下面创建一个示例工程，同时验证局域网页面和 Agent 工具。已有工程跳过创建，按实际契约调整或移除 `--call app_info`。

```sh
python vpp.py doctor
python vpp.py lookup http mcp --no-recipe --format json
python vpp.py new-app my-assistant --components agent device --agent-tool --lan-page
python vpp.py verify apps/my-assistant --call app_info --delivery-report dist/delivery.json
```

`verify` 自动核对 MCP 工具名和输入输出结构。仅显式指定 `--call` 才会执行工具。成功后查看 `delivery` 中的已验证项、未验证项和安装包摘要。失败时按 `stage`、`code` 和 `hint` 处理，避免交付旧包。

首次 `doctor` 用 uv 或 Python 自带的 venv 和 pip，按 [跨平台锁文件](sdk/requirements-studio.lock) 下载依赖到 `.vpp/`，后续直接复用。无需激活环境、下载 SDK、使用 WSL 或启动浏览器。[Agent 指引](docs/agents/README.zh-CN.md) 说明离线方式和失败处理。

- 根据需求选 `--components agent`（对话技能）、`--components device`（设备程序）或两者。按需增加 `--agent-tool` 和 `--lan-page`。
- `verify` 自动静态检查、限时仿真、运行已有测试、打包并校验。成功后从 JSON 的 `output` 获取 `dist/my-assistant-1.0.0.vbot` 路径。仅 Agent 的工程没有设备进程，仿真标记为跳过。业务行为需要单独编写断言。
- 想手动调试时，运行 `python vpp.py dev apps/my-assistant`。

## 产品版本（SKU）与安装方式说明

产品包含 **`MAX`**、**`DEV`**、**`EDU`** 三种型号，不同型号的设备登录权限与 VPP 应用安装方式如下：

| 产品 SKU | 是否支持登录设备并使用 `/opt/vita/vpp_cli` | VPP 应用（`.vbot`）安装方式 |
| --- | --- | --- |
| **`DEV`** | 支持 | 支持登录设备通过 `/opt/vita/vpp_cli` 安装调试（或通过 Vbot 手机 App 安装） |
| **`EDU`** | 支持 | 支持登录设备通过 `/opt/vita/vpp_cli` 安装调试（或通过 Vbot 手机 App 安装） |
| **`MAX`** | **不支持** | **仅支持通过 Vbot 手机 App 安装与管理** |

> **重要说明**：**仅 `DEV` 与 `EDU` 两类设备的用户**可以登录机器人设备并使用 `/opt/vita/vpp_cli` 工具进行本地安装、启动与调试；**`MAX` 及其他非 `DEV`/`EDU` 型号的用户**不支持登录设备，仅可通过 **Vbot 手机 App** 安装和使用 VPP 应用。
