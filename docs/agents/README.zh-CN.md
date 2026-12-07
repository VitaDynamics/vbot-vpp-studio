# 在 Coding Agent 中使用 VBOT VPP Studio

<p align="center"><a href="README.md">English</a> | 中文</p>

`vbot-vpp-studio` 开箱即用，自动适配 Codex、Claude Code、Cursor、OpenCode 与 Antigravity：

| Agent 工具 | Skill 自动发现路径 | 入口说明文件 |
| --- | --- | --- |
| Codex / OpenCode / Antigravity | `.agents/skills/` -> `skills/` | `AGENTS.md` / `AGENTS.zh-CN.md` |
| Claude Code | `.claude/skills/` -> `skills/` | `CLAUDE.md` -> `AGENTS.md` |
| Cursor / 通用 Coding Agent | `skills/` + `catalog/` | `AGENTS.md` / `AGENTS.zh-CN.md` |

## 推荐的 Agent 开发流程

1. **环境检查（Setup）**：让 Agent 检查开发机环境、Python 3.10 与离线依赖（`vpp-workspace-setup`）。
2. **架构设计与精准查询（Design & Lookup）**：用自然语言描述机器人行为，Agent 通过 `python3 tools/cli/vpp_dev.py lookup <关键词...>` 单次精准获取目标能力上限、精确 SDK 签名与对应配方代码（避免通读超长文档），给出应用形态与最小权限清单（`vpp-app-architect`）。
3. **代码实现（Build）**：Agent 从 `templates/` 初始化工程到 `apps/<app_id>/`，并结合 `recipes/` 中的标准范例完成实现（`vpp-app-builder`）。
4. **仿真与验收（Verify）**：Agent 执行 `vpp_dev.py check` 静态门禁、在 `simulator/mock_runtime` 中运行本地仿真测试，并完成 `pack-app` 与 `validate`（`vpp-app-verify`）。
5. **真机部署（Deploy）**：**`DEV` / `EDU`** 型号用户可登录设备按 `/opt/vita/vpp_cli` 命令安装并验收（`vpp-app-deploy`）；**`MAX`** 及其他型号用户不支持登录设备，需通过 **Vbot 手机 App** 安装 VPP 应用。
