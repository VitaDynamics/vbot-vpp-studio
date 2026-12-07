# 官方应用工程模板（Templates）

<p align="center"><a href="README.md">English</a> | 中文</p>

使用 `python3 tools/cli/vpp_dev.py new-app <app_id> --template <模板名>` 即可基于以下四套标准模板一键初始化工程：

| 模板名称 | 应用形态 | 典型适用场景 |
| --- | --- | --- |
| [`agent-mcp-app`](agent-mcp-app/) | Device + Agent（`python310-s100-v1`） | 语音驱动的机器人工具应用，内置 MCP 服务、`SKILL.md` 与 `contracts/mcp-tools.json` |
| [`device-web-app`](device-web-app/) | 纯 Device（`python310-s100-v1`） | 局域网 HTTP 控制台 / 状态面板 / 媒体播放应用，显式上报 `await runtime.ready()` |
| [`skill-only-app`](skill-only-app/) | 纯 Agent（`agent-content-v1`） | 纯对话工作流与技能提示词内容包（不启动设备侧 Python 进程） |
| [`vpu-codec-app`](vpu-codec-app/) | Device + 硬件 VPU（`python310-s100-v1`） | 相机 H.265 码流 + 地瓜 S100 硬件 VPU 解码（`codec.vpu.v1` + `executables`，详见 [`dev/README.zh-CN.md`](vpu-codec-app/dev/README.zh-CN.md)） |
