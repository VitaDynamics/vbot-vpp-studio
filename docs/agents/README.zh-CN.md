# 在 Coding Agent 中使用 VBOT VPP Studio

<p align="center"><a href="README.md">English</a> | 中文</p>

## 从链接到安装包

> 用 https://github.com/VitaDynamics/vbot-vpp-studio 给我做一个机器人电量看板，手机在局域网内能打开。请在本地仿真里改变电量，确认页面数据随之更新，再交付校验通过的 .vbot。

让 Agent 在可写目录克隆仓库，读取 [AGENTS.md](../../AGENTS.md) 和对应技能。可直接读 `skills/`，无需管理员权限或目录软链接。已有工程复用原目录。

Windows、Linux、macOS 都在仓库根目录运行。示例中的 `python` 可换成 `python3` 或 Windows 的 `py -3`，使用 CPython 3.10–3.14。只有 uv 时，将 `python vpp.py` 换成 `uv run --no-project --python 3.13 vpp.py`。Windows 离线包使用 `.\vpp.exe`。Device 代码保持兼容 Python 3.10。

没有 Python 和 uv 时，用 Windows PowerShell 的 `.\tools\bootstrap.ps1 doctor` 或 Linux、macOS 的 `sh tools/bootstrap.sh doctor`。后续命令沿用相同前缀。首次需要联网，脚本校验 uv 并将工具和 Python 安装到仓库的 `.vpp/`。

```sh
python vpp.py doctor
python vpp.py lookup http mcp --no-recipe --format json
python vpp.py new-app my-assistant --components agent device --agent-tool --lan-page
python vpp.py verify apps/my-assistant --call app_info --delivery-report dist/delivery.json
```

### 判断本次交付是否成功

- 仅在退出码为 0 且标准输出 JSON 的 `ok` 为真时交付。自动化命令失败时读取 `stage`、`code`、`message`、`hint`。例如 `APP_EXISTS` 表示应复用已有工程或更换路径。帮助和默认的 `lookup` 成功输出供人阅读，程序查询时加 `--format json`。
- 有内部 MCP 的应用会在业务调用前自动执行 `tools/list`。工具名称、输入或输出结构与契约不一致时返回 `MCP_CONTRACT_MISMATCH` 并停止打包。只在需要验证实际行为时传入明确的 `--call` 和参数。核对工具列表不会执行工具。
- `verify` 成功后读取 `delivery`。用 `verified` 和 `not_verified` 区分验证范围，查看 HTTP 状态、`tools_called`、`tools_not_called`、场景断言通过数和应用测试统计。仿真不能确认真机效果。对照 `artifact` 中的文件名、字节数和 SHA-256 检查产物，当前机器上的完整路径在顶层 `output` 中。
- `--delivery-report` 可将该摘要单独写入工程外的 JSON，适用于纯 Agent 和含 Device 的应用。含 Device 的应用可另用 `--report` 记录仿真数据。两个输出和场景使用不同路径。失败后可能仍有上次的文件，不能作为本次交付凭据。分享前检查文件名和权限清单，原始工具结果、详细事件和控制台输出留在本机。
- 用 `python vpp.py verify examples/battery-board` 复现[电量看板](../../examples/battery-board/)的网关测试。三平台 CI 还会在 Chromium 中保持页面打开，确认读数随模拟电量变化。

- 首次 `doctor` 在仓库的 `.vpp/` 下按平台和 Python 版本创建独立环境，下载并校验 wheel，测试仿真通信、图片传输、打包和校验。保留已有 `.venv`。离线或安装失败时见[环境准备](../../skills/vpp-workspace-setup/SKILL.md)。
- 先查询能力，再[选组件](../../skills/vpp-app-architect/SKILL.md)、[实现业务](../../skills/vpp-app-builder/SKILL.md)。示例只创建骨架。电量看板还需添加测试，改变模拟电量并请求网关后的页面和数据接口，断言读数发生变化。
- [验证与交付](../../skills/vpp-app-verify/SKILL.md)使用 `verify`。标准输出为一份 JSON，安装进度和测试日志在标准错误。失败时看 `stage` 和 `message`，修复后重试。仿真报告和安装包分开放在 `dist/`。仿真和测试会执行本地代码，只运行可信工程。
- 真机部署按用户要求单独进行。[安装说明](../../skills/vpp-app-deploy/SKILL.md)区分了 DEV、EDU 与 MAX 的安装方法。

## 交付前检查

- 源码环境缺少依赖时运行 `python vpp.py doctor --repair`。此命令仅重装当前工作区托管环境内的依赖。离线包缺损时重新解压。
- 用 `python vpp.py check apps/my-assistant --files` 预览文件清单。检查器、打包器和校验器会拒绝常见的本地环境文件、密钥文件和日志。文件名检查无法识别正常源码或素材中的全部敏感内容。
- 通过 `verify` 返回的 `required_capabilities` 和 `optional_capabilities` 核对权限。失败时按 `stage` 和 `code` 处理。遇到 `OUTPUT_CONFLICT` 选择独立文件名，遇到 `SCENARIO_ASSERTION_FAILED` 检查行为和断言。参见[场景断言与报告](../../simulator/README.zh-CN.md)。
- 交付时分享校验通过的包和必要的摘要。绝对路径、工具返回值、详细报告和进程日志留在本机，分享前手动检查。

## Agent 入口

| Agent 工具 | Skill 自动发现路径 | 入口说明文件 |
| --- | --- | --- |
| Codex / OpenCode / Antigravity | `.agents/skills/` -> `skills/` | `AGENTS.md` / `AGENTS.zh-CN.md` |
| Claude Code | `.claude/skills/` -> `skills/` | `CLAUDE.md` -> `AGENTS.md` |
| Cursor / 通用 Coding Agent | `skills/` + `catalog/` | `AGENTS.md` / `AGENTS.zh-CN.md` |
