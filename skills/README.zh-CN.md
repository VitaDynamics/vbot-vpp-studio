# Coding Agent 技能目录（Skills）

<p align="center"><a href="README.md">English</a> | 中文</p>

所有技能均通过 `.agents/skills/` 与 `.claude/skills/` 自动共享给 Codex、Claude Code、Cursor、OpenCode 与 Antigravity：

- [`vpp-workspace-setup`](vpp-workspace-setup/SKILL.md) — 检查开发机环境、Python 3.10 虚拟环境与离线 SDK 依赖安装。
- [`vpp-app-architect`](vpp-app-architect/SKILL.md) — 将用户需求映射为 VPP 1.0.0 应用形态、最小能力集与清单设计。
- [`vpp-app-builder`](vpp-app-builder/SKILL.md) — 从模板初始化并编写规范的 VPP Python 应用、Web 页面、MCP 工具与 Skill。
- [`vpp-app-verify`](vpp-app-verify/SKILL.md) — 运行静态门禁检查、本地 `simulator/mock_runtime` 仿真测试以及 `.vbot` 打包校验。
- [`vpp-app-deploy`](vpp-app-deploy/SKILL.md) — 上传、安装、运行、日志排障与升级机器人上的 `.vbot` 安装包。
- [`vpp-vpu-codec`](vpp-vpu-codec/SKILL.md) — 开发地瓜 S100 硬件 VPU H.264/H.265 编解码辅助程序（`codec.vpu.v1`）。
