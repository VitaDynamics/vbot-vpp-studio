# AGENTS.zh-CN.md — VBOT VPP Studio

[English](AGENTS.md) | 中文

本仓库是面向任意 Coding Agent 的 **VPP 1.0.0 应用开发与本地仿真工作空间**（`vbot_app_sdk 1.0.0`，支持的机器人系统软件版本见 `docs/compatibility.zh-CN.md`）。

## 黄金守则（动手前必读）

1. **禁止猜测能力 ID 或 SDK 方法签名 —— 优先使用 `vpp_dev.py lookup` 单次精准查询（高 Token 利用率）**：
   - 运行 `python3 tools/cli/vpp_dev.py lookup --list` 获取 23 行全能力索引，或运行 `python3 tools/cli/vpp_dev.py lookup <关键词...>`（如 `bev depth ear_light teleop usb screen http mcp`）一次性获取目标能力的 ID、前置依赖、`max_hz` 上限、精确 SDK 签名与数据模型，以及对应可运行 `recipe.py` 范例（仅在需要详细说明时加 `--with-guide` 切片读取对应小节；**不要**整篇读取 2,500 行开发指南或 1,000 行全量 API 索引）；
   - 用户提出超出公开目录的能力时，应如实说明边界，禁止编造接口。
2. **按最小形态与最小权限原则设计应用**：
   - 纯对话编排 -> `templates/skill-only-app`（`agent-content-v1`，不启动 Python 进程）；
   - 本地网页/媒体/传感器自动化 -> `templates/device-web-app`（`python310-s100-v1`，显式调用 `await runtime.ready()`）；
   - 语音工具交互 -> `templates/agent-mcp-app`（`python310-s100-v1`，`SKILL.md` + `contracts/mcp-tools.json`）；
   - S100 硬件 VPU 编解码 -> `templates/vpu-codec-app`（`codec.vpu.v1` + `components.device.executables`）。
   - 相机能力选型：**拍照、单帧抓拍、低频静图识别类应用**使用 `camera.jpeg.v1`（`robot.camera.capture_jpeg()`，1 Hz 限频）；**视频录制、实时图传、连续视觉处理类任务**使用 `camera.{left|right}.video.h265*.v1`（`robot.camera.open_video()`，需解码像素帧时配合 `codec.vpu.v1` 硬件解码），不要用 JPEG 轮询模拟视频流。
   - 动作与表情编排：参考 `catalog/actions.json` 中的 22 项默认预设名称并在运行时与 `await robot.capabilities(ctx)` 取交集；`robot.expression.show()` 仅接受预设名称字符串（禁止传入数字 ID）。需要单独执行肢体动作、跨模态混搭或随机组合时，对 `robot.actions.play()` 传入 `components="motion"` 并按需叠加 `expression.show()`、`ear_light.set()` 与语音/音频接口。
   - `max_hz` 采样频率红线：调用 `watch` / `open_bev_map` / `open_depth` / `data.subscribe` / `streams.open` 时，`max_hz` 不得超过 `catalog/capabilities.json` 中对应能力的 `max_hz` 上限（超限不会自动截断，而是直接抛出 `AppError("BAD_REQUEST")`）；对 `supports_max_hz_downsample: false` 的能力（事件流、H.265、麦克风、遥控语音）必须省略 `max_hz`。
   - 公开 LAN HTTP 命名与路由规范：`manifest.json` 中公开 HTTP 服务名统一建议为 `"web"`（外网路径 `/apps/<app_id>/web/`），前端首页挂 `GET /`，静态资源挂 `/assets/*`，后端接口挂 `/api/*`；前端页面一律使用相对路径 `./api/...` 与 `./assets/...`（严禁写死绝对根路径 `/api/...`）。
   - 升级与数据边界：当前 VPP 1.0.0 **不支持无损升级**，升级无法保留应用私有 `/data` 数据，卸载后重装也无法恢复旧版数据。
   - 应用包体积上限：最终 `.vbot` 归档包硬上限 **512 MiB**（解压后载荷 ≤ **1 GiB**、最多 **10,000 个文件**、单文件路径 ≤ **256 字符**、元数据 ≤ **1 MiB**）；`vpp_dev.py check` 会前置预警/拦截，`pack-app` 与 `validate` 强制校验。
3. **默认工作区隔离**：新应用写在 `apps/<app_id>/`，打包产物输出至 `dist/`，不要修改 `sdk/python/vbot_app_sdk/` 或 `tools/packager/`。
4. **交付前必须走完闭环验证**：
   - 静态自检：`python3 tools/cli/vpp_dev.py check apps/<app_id>`
   - 本地仿真：`simulator.mock_runtime.MockVppHost` 单元测试或 `python3 tools/cli/vpp_dev.py sim apps/<app_id>`
   - 打包校验：`python3 tools/cli/vpp_dev.py pack-app apps/<app_id> --output dist/<app_id>-1.0.0.vbot` 与 `python3 tools/cli/vpp_dev.py validate dist/<app_id>-1.0.0.vbot`

## 任务路由（Skills）

| 任务阶段 | 对应 Skill |
| --- | --- |
| 检查开发环境、Python 3.10 与离线依赖安装 | [skills/vpp-workspace-setup/SKILL.md](skills/vpp-workspace-setup/SKILL.md) |
| 需求可行性评估、应用形态选型与清单设计 | [skills/vpp-app-architect/SKILL.md](skills/vpp-app-architect/SKILL.md) |
| 从模板生成工程并编写代码、MCP 契约与 Skill | [skills/vpp-app-builder/SKILL.md](skills/vpp-app-builder/SKILL.md) |
| 本地 Mock 仿真测试、静态门禁、打包与校验 | [skills/vpp-app-verify/SKILL.md](skills/vpp-app-verify/SKILL.md) |
| 上传到机器人设备、安装、运行、验收与升级 | [skills/vpp-app-deploy/SKILL.md](skills/vpp-app-deploy/SKILL.md) |
| 开发地瓜 S100 硬件 VPU 编解码辅助程序 | [skills/vpp-vpu-codec/SKILL.md](skills/vpp-vpu-codec/SKILL.md) |

## 机器可读事实源

- `catalog/capabilities.json` — VPP 1.0.0 全部公开能力、前置依赖与速率/带宽上限。
- `catalog/actions.json` — 默认开放的 22 项动作与表情预设名称目录（仅预设名称，不含内部数字 ID）。
- `catalog/sdk-api-index.json` — `vbot_app_sdk` 全部公开类、方法与数据模型索引。
- `catalog/error-codes.json` — 标准 `AppError.code` 错误码分类。
- `catalog/runtime-packages.json` — 设备端预装 Python 3.10 运行时依赖包清单。
- `schemas/manifest.v1.0.0.schema.json` 与 `schemas/mcp-tools.schema.json` — 严格 JSON Schema。
- `docs/guides/vpp-sdk-developer-guide.md` — 完整 VPP 1.0.0 开发者指南与端到端范例。
- `CONTRIBUTING.zh-CN.md` — 新增能力与文档维护 8 层规范（向本仓库补充新能力时遵循）。
