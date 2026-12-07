# Starter App Templates

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Scaffold a new project from any official template with `python3 tools/cli/vpp_dev.py new-app <app_id> --template <name>`:

| Template | App Profile | Typical Use Cases |
| --- | --- | --- |
| [`agent-mcp-app`](agent-mcp-app/) | Device + Agent (`python310-s100-v1`) | Voice-controlled robot tools with internal MCP server + `SKILL.md` + `contracts/mcp-tools.json` |
| [`device-web-app`](device-web-app/) | Device-only (`python310-s100-v1`) | LAN HTTP dashboard / media controller with explicit `await runtime.ready()` |
| [`skill-only-app`](skill-only-app/) | Agent-only (`agent-content-v1`) | Pure conversation workflow & prompt instructions (no Python process) |
| [`vpu-codec-app`](vpu-codec-app/) | Device + Native VPU (`python310-s100-v1`) | Camera H.265 stream + direct S100 hardware VPU decode (`codec.vpu.v1` + `executables`, see [`dev/README.md`](vpu-codec-app/dev/README.md)) |
