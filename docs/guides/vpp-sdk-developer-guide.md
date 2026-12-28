# VPP Python SDK 开发指南（VPP 1.0.0 / `vbot_app_sdk 1.0.0`）

> **适用 SDK 与规范**：`vbot_app_sdk 1.0.0`（VPP 开放规范 `spec_version: "1.0.0"`，运行环境 `python310-s100-v1`；支持的机器人系统软件版本见[版本兼容矩阵](../compatibility.zh-CN.md)）
> **面向读者**：具备基础 Python（含 `asyncio`）能力、使用 VPP SDK 在机器人设备上开发、打包并部署应用的开发者。

本文档配合 `vbot-vpp-studio` 仓库提供的 `sdk/`（Python 源码与依赖锁文件，二进制 wheel 通过 GitHub Releases 分发）、`tools/`、`templates/`、`recipes/` 及 `simulator/mock_runtime/` 构成完整开发材料。开发者无需获取平台源码、编译设备固件或配置内部通信地址，即可基于 `vbot_app_sdk` 构建独立的机器人应用，涵盖机器人动作与交互、遥控输入（`robot.teleop.v1`）、音频/屏幕/视频媒体、U 盘只读存储、传感器与感知数据、局域网 Web 入口、语音助手 MCP 工具与 Skill、可选 IPv4 出站联网以及 S100 硬件 VPU 编解码能力。

---

## 目录

1. [能力总览与架构说明](#1-能力总览与架构说明)
2. [应用清单（manifest.json）、能力目录与资源边界](#2-应用清单manifestjson能力目录与资源边界)
3. [SDK 接口详细参考与示例代码](#3-sdk-接口详细参考与示例代码)
   - [3.1 运行时、上下文与基础客户端](#31-运行时上下文与基础客户端)
   - [3.2 机器人动作、表情、耳灯与基础运动控制](#32-机器人动作表情耳灯与基础运动控制)
   - [3.3 语音合成（TTS）、原始 PCM 流与音频焦点](#33-语音合成tts原始-pcm-流与音频焦点)
   - [3.4 U 盘只读存储访问（robot.storage.usb）](#34-u-盘只读存储访问robotstorageusb)
   - [3.5 平台解码音频文件播放与音量控制（robot.audio）](#35-平台解码音频文件播放与音量控制robotaudio)
   - [3.6 屏幕静态图片、GIF 动图、轮播与转场（robot.screen）](#36-屏幕静态图片gif-动图轮播与转场robotscreen)
   - [3.7 本地视频文件播放（robot.video）](#37-本地视频文件播放robotvideo)
   - [3.8 设备只读状态读取与聚合快照（StateReader）](#38-设备只读状态读取与聚合快照statereader)
   - [3.9 设备事件流订阅（EventReader）](#39-设备事件流订阅eventreader)
   - [3.10 只读设备查询（电机固件版本与相机标定）](#310-只读设备查询电机固件版本与相机标定)
   - [3.11 相机抓拍、H.265 视频流、BEV 栅格、校正深度图与音频输入](#311-相机抓拍h265-视频流bev-栅格校正深度图与音频输入)
   - [3.12 通用数据目录、查询与二进制流（robot.data / robot.streams）](#312-通用数据目录查询与二进制流robotdata--robotstreams)
   - [3.13 发布 Agent MCP 工具服务与 Skill 协作](#313-发布-agent-mcp-工具服务与-skill-协作)
   - [3.14 公开 LAN HTTP Web 服务入口（services.http.v1）](#314-公开-lan-http-web-服务入口serviceshttpv1)
   - [3.15 IPv4 出站联网（network.internet.v1）](#315-ipv4-出站联网networkinternetv1)
   - [3.16 硬件 VPU 编解码直通（codec.vpu.v1）](#316-硬件-vpu-编解码直通codecvpuv1)
   - [3.17 遥控输入（robot.teleop.v1）](#317-遥控输入robotteleopv1)
   - [3.18 时区与低功耗](#318-时区与低功耗)
4. [超时约定、错误码与工程最佳实践](#4-超时约定错误码与工程最佳实践)
5. [使用 SDK 从零开发、构建与部署完整 VPP 应用](#5-使用-sdk-从零开发构建与部署完整-vpp-应用)
6. [附录：能力边界说明](#6-附录能力边界说明)

---

## 1. 能力总览与架构说明

### 1.1 VPP 1.0.0 核心能力全景

**VPP 开放规范 1.0.0**（`vbot_app_sdk 1.0.0`）提供完整的设备端应用沙箱、Python SDK 与工具链能力：

| 能力域 | 核心特性 |
| --- | --- |
| **应用形态与服务入口** | 支持 **纯 Device**、**纯 Agent（Skill-only）**、**Device + Agent** 三种应用形态；支持 **公开 LAN HTTP 服务** 与 **内部 MCP 工具 + Skill** 协同 |
| **时区与低功耗** | 使用设备本地时间或指定城市时区，订阅低功耗状态和请求切换 |
| **机器人动作与交互** | 预置动作发现与单次/有限循环播放、屏幕表情、6 种模式 RGB 耳灯、站立/趴下/头部角度控制、归一化摇杆遥控输入（`robot.teleop.v1`）、统一任务组取消与输入打断观测 |
| **音频与语音输出** | 文本 TTS 播报、16 kHz 单声道原始 PCM 流式推流与音频焦点观测、平台解码 MP3/FLAC/WAV 音频文件播放（含暂停/跳转/音量/无缝接歌） |
| **屏幕与视频展示** | JPEG/PNG/GIF 单图展示与 1,000 项轮播（支持 `crossfade`/`fade_black`/`slide` 转场与遮挡暂停）、MP4/MOV/M4V 本地视频播放（H.264/H.265 + AAC-LC/MP3 伴音） |
| **U 盘只读存储** | 外置 U 盘挂载快照、热插拔监听、递归分页遍历、分块/流式字节读取，且 `UsbFileRef` 可直接交付音视频与屏幕接口播放 |
| **设备只读感知与媒体流** | 电池 BMS、里程计、姿态/运动状态、遥控器连接与 UWB 测距、融合定位、2D 目标检测、姿态关键点、局部 2D LiDAR BEV 占用高度栅格、校正 `stereo_right` 深度图、触摸/按键/语音事件、电机固件查询、双目相机标定/1 Hz JPEG 抓拍/H.265 实时码流、麦克风多通道 PCM 流、遥控器 ADPCM 录音 |
| **联网与硬件加速** | 可选沙箱 IPv4 TCP/UDP 出站联网（`network.internet.v1`）；可选 S100 硬件 VPU 编解码直通（`codec.vpu.v1` + AArch64 原生辅助程序） |
| **资源与生命周期管理** | Device 共享资源池（3 GiB 内存上限、默认 8 并发、64 MiB 私有 `/data`）；平台持久化用户 `run/stop` 运行意图实现开机恢复；**当前版本不支持无损升级，升级及卸载重装均不保留/恢复旧版 `/data` 数据** |

### 1.2 系统架构与职责分工

| 开发者负责 | VPP 平台负责 |
| --- | --- |
| 编写 `manifest.json`、业务 Python 代码、可选 Web 前端、可选 MCP 工具契约与 `SKILL.md`、打包资源 | 应用包完整性校验、安装与卸载事务、私有 `/data` 数据卷管理、沙箱隔离与运行意图恢复 |
| 业务状态机、后台长任务编排、幂等键（`task_id` / `operation_id` / `playback_id` / `content_id`）维护、错误恢复与退出清理 | 注入运行配置与一次性凭据、提供安全通信与数据/媒体通道、执行控制仲裁与安全准入、隔离媒体编解码处理、注册/撤销 LAN HTTP 路由及语音助手 Skill/MCP |

```mermaid
sequenceDiagram
    participant U as 用户 / 局域网浏览器 / 语音助手
    participant G as 设备网关 / 语音助手服务
    participant P as VPP 平台服务
    participant A as VPP 应用 (vbot_app_sdk)
    participant R as 机器人控制与感知服务

    P->>A: 启动沙箱并注入运行配置与凭据
    A->>P: runtime.ready() 或启动内部 MCP 服务
    P->>G: 注册 LAN HTTP 路由 / 发布实例 Skill 与 MCP
    U->>G: 网页 HTTP 请求 / 自然语言触发 MCP 工具
    G->>A: 转发请求（含鉴权凭据 / 执行上下文）
    A->>P: 通过 SDK 请求控制、媒体、U 盘或只读数据
    P->>R: 执行安全准入仲裁、隔离媒体处理或数据订阅
    R-->>A: 返回状态回执、出声/翻页确认或传感器样本
    A-->>U: 返回真实业务状态或响应内容
```

### 1.3 设备内置 Python 运行环境

设备镜像统一提供 **CPython 3.10**（`python310-s100-v1`）、`vbot_app_sdk` 以及以下预装第三方库（设备端不支持在线 `pip install`）：

- **Web / ASGI / HTTP 客户端**：`starlette`、`uvicorn`、`sse-starlette`、`httpx`、`httpx-sse`、`python-multipart`、`anyio`
- **MCP 与数据校验**：`mcp==1.30.0`、`pydantic`、`pydantic-settings`、`jsonschema`
- **安全与工具**：`cryptography`、`PyJWT`、`python-dotenv`、`certifi`、`click`

---

## 2. 应用清单（`manifest.json`）、能力目录与资源边界

### 2.1 三种应用形态与就绪机制

| 应用形态 | `components` 声明 | `runtime_profile` | 就绪方式 | 典型场景 |
| --- | --- | --- | --- | --- |
| **纯 Device** | 仅 `device` | `python310-s100-v1` | 显式调用 `await runtime.ready()` | U 盘音乐/视频播放器、局域网 Web 控制台、设备状态监控、相册轮播 |
| **纯 Agent（Skill-only）** | 仅 `agent`（仅 `skills`，无 `internal_mcp`） | `agent-content-v1` | 平台向语音助手发布 Skill，不启动 Python 进程 | 纯对话工作流、知识/提示词编排（不占 Device 并发名额，不创建数据卷） |
| **Device + Agent** | `device` + `agent`（必含 1 个 `skills`，可选 `internal_mcp`） | `python310-s100-v1` | 无 MCP 时调用 `runtime.ready()`；有 MCP 时由平台校验工具契约；**若同时提供公开 HTTP，则必须先绑定监听再调用 `runtime.ready()`** | 语音对话驱动的机器人交互应用、智能表演、带 Web 管理页的语音助手插件 |

> **重要约束**：
> - 开机恢复由平台持久化用户的 `run` / `stop` 运行意图控制，清单中无需且不可声明 `startup` 字段。
> - `components.agent` 必须包含且仅包含 **1 个** Skill 目录（位于 `agent/skills/<skill-name>/SKILL.md`），不能只声明 `internal_mcp` 而不提供 Skill。
> - `device/requirements.lock`：仅在声明了 `internal_mcp` 时写入 `mcp==1.30.0`；无 MCP 的 Device 应用留空（可含注释）。

### 2.2 `manifest.json` 字段完整说明

`manifest.json` 必须是严格 UTF-8 编码的 JSON 对象（文件上限 1 MiB），不允许注释、重复 key、非有限数值或规范外任意字段。

#### 顶层字段总览

| 字段 | 是否必填 | 类型 | 取值规则与含义 |
| --- | --- | --- | --- |
| `spec_version` | **必填** | `string` | VPP 开放规范版本，当前固定为 `"1.0.0"`。 |
| `app_id` | **必填** | `string` | 应用唯一标识，匹配 `^[a-z][a-z0-9_-]{0,47}$`（1–48 字符，小写字母开头，可含数字、`_`、`-`）。 |
| `version` | **必填** | `string` | 应用版本号，匹配 `^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$`（1–64 字符，例如 `"1.0.0"`），发新版本时须修改。 |
| `components` | **必填** | `object` | 组件声明对象，支持 `device` 与 `agent` 两个子项，**至少声明其一**。 |
| `compatibility` | **必填** | `object` | 运行环境配置档与能力依赖声明（`runtime_profile`、`required_capabilities`、`optional_capabilities`）。 |
| `display` | 可选 | `object` | 应用展示信息；若声明此对象，则内部的 `name` 与 `description` 均为必填非空字符串。 |
| `services` | 条件必填 | `object` | 逻辑服务映射表，最多 2 项（至多 1 个公开 LAN HTTP + 1 个内部 MCP）。声明了 `internal_mcp` 或需开放 Web 入口时必填；服务名匹配 `^[a-z][a-z0-9_-]{0,47}$`。 |
| `limits` | 可选 | `object` | Device 运行资源档位配置（`resource_profile`、可选 `background`）。 |
| `data` | 可选 | `object` | 私有持久化目录配置（`schema_version`、`private_directory`）；纯 Agent 包无需声明。 |
| `build` | 自动生成 | `object` | 打包产物校验信息（`files` 与 `runtime_digest`），由打包工具自动写入，**开发者勿在源清单手写**。 |

#### 各子对象字段详情

| 所属对象 | 字段名 | 是否必填 | 类型 | 取值规则与含义 |
| --- | --- | --- | --- | --- |
| `display` | `name` | 声明 `display` 时**必填** | `string` | 应用显示名称，不可为空白字符串。 |
| `display` | `description` | 声明 `display` 时**必填** | `string` | 应用功能简介，不可为空白字符串。 |
| `components.device` | `target` | 声明 `device` 时**必填** | `string` | 目标硬件配置标识，当前固定为 `"s100"`。 |
| `components.device` | `runtime` | 声明 `device` 时**必填** | `string` | 执行语言运行时，当前固定为 `"python"`。 |
| `components.device` | `entry` | 声明 `device` 时**必填** | `string` | Python 入口文件路径，须位于 `device/` 下且以 `.py` 结尾（如 `"device/main.py"`）。 |
| `components.device` | `dependencies` | 声明 `device` 时**必填** | `string` | 依赖锁定文件路径，须位于 `device/` 下（如 `"device/requirements.lock"`）。声明 `internal_mcp` 时内容须为 `mcp==1.30.0`，否则须为空（允许注释与空行）。 |
| `components.device` | `executables` | 可选 | `list[string]` | 随包附带的原生辅助可执行文件列表（常配合 `codec.vpu.v1` 调用硬件编解码器），最多 16 项、不可重复，路径须位于 `device/` 下，每个文件须为合法的 **AArch64 小端 ELF**（安装后自动赋予 `0555` 可执行权限）。 |
| `components.agent` | `skills` | 声明 `agent` 时**必填** | `list[string]` | Skill 目录路径列表，**须恰好包含 1 项**，路径位于 `agent/skills/<skill-name>`，其下须有 `SKILL.md`（≤ 64 KiB），且 Frontmatter 中的 `name` 须与目录末段一致、含非空 `description`。 |
| `components.agent` | `internal_mcp` | 可选 | `object` | 内部 MCP 服务引用；**仅当同时声明 `components.device` 时允许配置**。 |
| `components.agent.internal_mcp` | `service` | 声明 `internal_mcp` 时**必填** | `string` | 逻辑服务名，匹配 `^[a-z][a-z0-9_-]{0,47}$`，须与 `services` 中对应条目同名。 |
| `components.agent.internal_mcp` | `path` | 声明 `internal_mcp` 时**必填** | `string` | MCP 挂载路径，当前固定为 `"/mcp"`。 |
| `components.agent.internal_mcp` | `contract` | 声明 `internal_mcp` 时**必填** | `string` | 工具契约 JSON 路径，须位于 `contracts/` 下（如 `"contracts/mcp-tools.json"`），最多 64 个工具，且所有工具 `inputSchema` 须为 `additionalProperties: false` 的封闭对象。 |
| `services.<mcp_name>` | `protocol` | 声明内部 MCP 服务时**必填** | `string` | 内部 MCP 传输协议，固定为 `"streamable-http"`。 |
| `services.<mcp_name>` | `allowed_callers` | 可选 | `list[string]` | 允许调用方列表，默认且仅支持 `["platform.harness"]`。 |
| `services.<http_name>` | `protocol` | 声明公开 HTTP 服务时**必填** | `string` | 公开 Web 服务协议，固定为 `"http"`（仅 `device` 应用可用）。 |
| `services.<http_name>` | `exposure` | 声明公开 HTTP 服务时**必填** | `string` | 服务暴露范围，当前固定为 `"lan"`（经设备 9080 端口局域网网关转发）。 |
| `compatibility` | `runtime_profile` | **必填** | `string` | 运行配置档：含 `device` 组件时固定为 `"python310-s100-v1"`；纯 `agent` 包固定为 `"agent-content-v1"`。 |
| `compatibility` | `required_capabilities` | **必填** | `list[string]` | 必选能力 ID 列表（最多 64 项，不可重复，均须为已登记能力 ID；纯 Agent 包须为 `[]`）。启动时强制探测，不可用则启动失败。 |
| `compatibility` | `optional_capabilities` | 可选 | `list[string]` | 可选能力 ID 列表（最多 64 项，不可与必选列表重复；纯 Agent 包须为 `[]`）。不可用时不阻塞启动，由应用运行时按能力结果降级。 |
| `limits` | `resource_profile` | 声明 `limits` 时**必填** | `string` | Device 资源档位，可选 `"audio-small-v1"`、`"device-state-small-v1"` 或 `"perception-small-v1"`。 |
| `limits` | `background` | 可选 | `boolean` | 后台运行标志，默认且当前仅支持 `false`（不影响常驻 HTTP/MCP 服务监听）。 |
| `data` | `schema_version` | 声明 `data` 时**必填** | `integer` | 私有数据目录结构版本，当前固定为 `1`。 |
| `data` | `private_directory` | 声明 `data` 时**必填** | `boolean` | 是否启用应用私有持久目录 `/data`，当前固定为 `true`。 |
| `build` | `files` | 打包自动写入 | `string` | 固定为 `"build/files.json"`，指向包内全量文件 SHA-256 索引。 |
| `build` | `runtime_digest` | 打包自动写入 | `string` | 构建对应运行库摘要，格式 `sha256:<64位小写十六进制>`。 |

#### 跨字段联动校验规则

- **能力与服务联动**：声明了公开 HTTP 服务时，必须在 `required_capabilities` 中包含 `services.http.v1`；声明 `services.http.state.v1` 时，必须在 `services` 中已声明公开 HTTP 服务。
- **能力前置依赖联动**：凡具备前置依赖的能力（详见 2.4 节目录表，如 `display.slideshow.v1` 依赖 `display.image.v1`、`audio.file.volume.v1` 依赖 `audio.file.v1`），须同时声明其基础能力。
- **组件与能力联动**：纯 Agent 包不得声明任何 Device 能力（`required_capabilities` 和 `optional_capabilities` 均须为空列表）或公开 HTTP 服务；声明 `internal_mcp` 必须同时存在 `components.device` 与 `components.agent.skills`。
- **Skill 大小预算**：`SKILL.md` 正文加上平台注入的实例工具映射后，整体大小不得超过 **64 KiB**。

### 2.3 典型 `manifest.json` 示例

#### 示例 A：纯 Device 应用（公开 LAN Web + U 盘 + 音频/图片/视频播放 + 出站联网）

```json
{
  "spec_version": "1.0.0",
  "app_id": "media-deck",
  "version": "1.0.0",
  "display": {
    "name": "本地媒体控制台",
    "description": "局域网网页控制 U 盘音乐、相册轮播与视频播放"
  },
  "components": {
    "device": {
      "target": "s100",
      "runtime": "python",
      "entry": "device/main.py",
      "dependencies": "device/requirements.lock"
    }
  },
  "services": {
    "web": {
      "protocol": "http",
      "exposure": "lan"
    }
  },
  "compatibility": {
    "runtime_profile": "python310-s100-v1",
    "required_capabilities": [
      "services.http.v1",
      "services.http.state.v1",
      "storage.usb.read.v1",
      "audio.file.v1",
      "audio.file.continue.v1",
      "audio.file.volume.v1",
      "display.image.v1",
      "display.slideshow.v1",
      "display.transition.v1",
      "display.image.animated.v1",
      "video.file.v1"
    ],
    "optional_capabilities": [
      "network.internet.v1",
      "device.data.v1",
      "sensor.bms_state.v1"
    ]
  },
  "limits": {
    "resource_profile": "audio-small-v1"
  },
  "data": {
    "schema_version": 1,
    "private_directory": true
  }
}
```

#### 示例 B：Device + Agent 应用（内部 MCP + Skill + 机器人交互 + 感知数据）

```json
{
  "spec_version": "1.0.0",
  "app_id": "interactive-host",
  "version": "1.0.0",
  "display": {
    "name": "互动小管家",
    "description": "结合语音工具、动作表情灯光与视觉传感的互动应用"
  },
  "components": {
    "device": {
      "target": "s100",
      "runtime": "python",
      "entry": "device/main.py",
      "dependencies": "device/requirements.lock"
    },
    "agent": {
      "skills": [
        "agent/skills/interactive-host"
      ],
      "internal_mcp": {
        "service": "host-mcp",
        "path": "/mcp",
        "contract": "contracts/mcp-tools.json"
      }
    }
  },
  "services": {
    "host-mcp": {
      "protocol": "streamable-http",
      "allowed_callers": [
        "platform.harness"
      ]
    }
  },
  "compatibility": {
    "runtime_profile": "python310-s100-v1",
    "required_capabilities": [
      "tts.speak.v1",
      "robot.operations.v1",
      "robot.operations.loop.v1",
      "input.interrupt.v1",
      "device.data.v1",
      "device.streams.v1",
      "sensor.bms_state.v1",
      "camera.jpeg.v1"
    ],
    "optional_capabilities": [
      "perception.detections2d.v1",
      "speech.events.v1"
    ]
  },
  "limits": {
    "resource_profile": "perception-small-v1"
  },
  "data": {
    "schema_version": 1,
    "private_directory": true
  }
}
```

#### 示例 C：纯 Agent（Skill-only）内容包

```json
{
  "spec_version": "1.0.0",
  "app_id": "daily-briefing-skill",
  "version": "1.0.0",
  "display": {
    "name": "日常播报助手",
    "description": "纯 Skill 对话编排包"
  },
  "components": {
    "agent": {
      "skills": [
        "agent/skills/daily-briefing-skill"
      ]
    }
  },
  "compatibility": {
    "runtime_profile": "agent-content-v1",
    "required_capabilities": [],
    "optional_capabilities": []
  }
}
```

### 2.4 全量 Capability 目录速查

> **依赖规则**：标注了“前置依赖”的能力，在清单的 `required_capabilities` 或 `optional_capabilities` 中必须同时声明其基础能力，否则打包校验直接拒绝。所有数据类能力均需先声明对应的平台基础能力（`device.data.v1` 或 `device.streams.v1`）。

#### A. 机器人控制与媒体输出能力（`control`）

| Capability ID | 前置依赖 | 对应 SDK 能力 |
| --- | --- | --- |
| `robot.operations.v1` | — | `actions.play`、`expression.show`、`ear_light.set`、`motion.stand/lie_down/head`、`Operation` |
| `robot.operations.loop.v1` | `robot.operations.v1` | `actions.play(..., repeat_for_ms=...)` 有限循环动作 |
| `system.power_control.v1` | — | `robot.system.set_power_saving(enabled)` 请求进入或退出低功耗 |
| `robot.teleop.v1` | — | `robot.teleop.session()` 归一化摇杆遥控输入（`set` / `move_for` / `stop` / `state` / `release`） |
| `tts.speak.v1` | — | `robot.speak` 文本语音播报 |
| `audio.session.v1` | — | `robot.open_audio` 与 `AudioSession` 原始 PCM 推流 |
| `audio.position.v1` | — | `AudioSession.state()` 中的已播放帧游标估计 |
| `audio.focus.v1` | — | `AudioSession.focus_state()` / `watch_focus()` 音频焦点观测 |
| `audio.file.v1` | — | `robot.audio.play_file` 与 `FilePlayback` 平台解码文件播放 |
| `audio.file.continue.v1` | `audio.file.v1` | `FilePlayback.play_next_if_uninterrupted()` 无缝接歌 |
| `audio.file.volume.v1` | `audio.file.v1` | `robot.audio.set_file_volume()` 当前 run 音乐/视频音轨增益 |
| `input.interrupt.v1` | — | `robot.watch_input()` / `robot.input_state()` 输入打断观测 |
| `display.image.v1` | — | `robot.screen.show_image()` 静图展示（JPEG/PNG） |
| `display.image.animated.v1` | `display.image.v1` | `show_image` / `show_slideshow` 播放 GIF 动图 |
| `display.slideshow.v1` | `display.image.v1` | `robot.screen.show_slideshow()` 轮播展示与播控 |
| `display.transition.v1` | `display.image.v1` | `Transition` 画面切换转场（`crossfade` / `fade_black` / `slide`） |
| `video.file.v1` | — | `robot.video.play_file()` 与 `VideoPlayback` 本地视频播放 |

#### B. 平台基础设施能力（`platform`）

| Capability ID | 前置依赖 | 对应能力 |
| --- | --- | --- |
| `services.http.v1` | — | 声明公开 LAN HTTP 服务（服务名统一建议为 `"web"`，访问地址 `http://<设备局域网地址>:9080/apps/<app_id>/web/`） |
| `services.http.state.v1` | `services.http.v1` | `runtime.service_state(name)` 查询网关路由注册状态 |
| `storage.usb.read.v1` | — | `robot.storage.usb` 挂载快照、热插拔监听、目录遍历及将 `UsbFileRef` 交给音视频/屏幕接口 |
| `storage.usb.file_read.v1` | `storage.usb.read.v1` | `usb.read()` / `usb.iter_bytes()` 由应用自行读取 U 盘文件字节 |
| `network.internet.v1` | — | 沙箱 IPv4 TCP/UDP 出站联网（可直接在沙箱用 `httpx` / `urllib` / `socket`） |
| `device.data.v1` | — | 使用 `robot.data` 及所有状态、事件、查询类设备只读数据接口 |
| `device.streams.v1` | — | 使用 `robot.streams` 及相机抓拍、H.265 视频流、BEV 栅格流、校正深度流、麦克风/遥控器音频流 |
| `codec.vpu.v1` | — | 硬件 VPU 编解码直通（向沙箱暴露地瓜 S100 VPU 设备节点与厂商多媒体库，供应用原生程序调用 `hb_mm_mc_*` 接口） |

#### C. 设备只读数据源能力（`state` / `event` / `query` / `continuous_media` / `bounded_result` / `utterances`）

| Capability ID | 类型 | 速率 / 突发上限 | `max_hz` 上限 / 降频支持 | 对应 SDK 入口 |
| --- | --- | --- | --- | --- |
| `sensor.bms_state.v1` | state | 64 KiB/s / 256 KiB | **10 Hz**（支持降频） | `robot.battery` |
| `navigation.odometry.v1` | state | 256 KiB/s / 256 KiB | **100 Hz**（支持降频） | `robot.odometry` |
| `motion.state.v1` | state | 64 KiB/s / 256 KiB | **10 Hz**（支持降频） | `robot.motion.state` |
| `remote.state.v1` | state | 64 KiB/s / 256 KiB | **20 Hz**（支持降频） | `robot.remote.state` |
| `location.geographic.v1` | state | 64 KiB/s / 256 KiB | **10 Hz**（支持降频） | `robot.location` |
| `camera.left.calibration.v1` / `camera.right.calibration.v1` | state | 64 KiB/s / 256 KiB | **2 Hz**（支持降频） | `robot.camera.calibration.get` |
| `perception.detections2d.v1` | state | 256 KiB/s / 256 KiB | **30 Hz**（支持降频） | `robot.vision.detections` |
| `input.touch.v1` | event | 64 KiB/s / 256 KiB | 100 Hz（不支持降频，勿传 `max_hz`） | `robot.input.touch.events` |
| `input.buttons.v1` | event | 64 KiB/s / 256 KiB | 100 Hz（不支持降频，勿传 `max_hz`） | `robot.input.buttons.events` |
| `perception.poses.v1` | event | 128 KiB/s / 256 KiB | 30 Hz（不支持降频，勿传 `max_hz`） | `robot.vision.poses.events` |
| `perception.bev_map.v1` | continuous_media | 512 KiB/s / 1 MiB | **10 Hz**（支持降频） | `robot.vision.open_bev_map` |
| `perception.depth.v1` | continuous_media | 3 MiB/s / 4 MiB | **10 Hz**（支持降频） | `robot.vision.open_depth` |
| `speech.events.v1` | event | 64 KiB/s / 256 KiB | 100 Hz（不支持降频，勿传 `max_hz`） | `robot.speech.events` |
| `system.power_state.v1` | state | 64 KiB/s / 256 KiB | 1 Hz 心跳，变化时另发（不降频） | `robot.system.watch_power_saving()` |
| `system.firmware_version.motor.v1` | query | 64 KiB/s / 256 KiB | —（单次查询） | `robot.system.motor_firmware.get` |
| `camera.jpeg.v1` | bounded_result | 4 MiB/s / ~4.05 MiB | 1 Hz 冷却限频（超频报 `RATE_LIMITED`） | `robot.camera.capture_jpeg` |
| `camera.{left\|right}.video.h265.v1` | continuous_media | 3 MiB/s / 8 MiB | 60 Hz（不支持降频，勿传 `max_hz`） | `robot.camera.open_video(profile="full")` |
| `camera.{left\|right}.video.h265.half.v1` | continuous_media | 1 MiB/s / 8 MiB | 60 Hz（不支持降频，勿传 `max_hz`） | `robot.camera.open_video(profile="half")` |
| `camera.{left\|right}.video.h265.quarter.v1` | continuous_media | 512 KiB/s / 8 MiB | 60 Hz（不支持降频，勿传 `max_hz`） | `robot.camera.open_video(profile="quarter")` |
| `audio.microphone.v1` | continuous_media | 512 KiB/s / 1 MiB | 100 Hz（不支持降频，勿传 `max_hz`） | `robot.audio.microphone.open` |
| `audio.remote.utterances.v1` | utterances | 64 KiB/s / 1 MiB | 1 Hz（不支持降频，勿传 `max_hz`） | `robot.audio.remote.utterances` |

### 2.5 资源档位与沙箱边界

- **可选 `limits.resource_profile`**：
  - `device-state-small-v1`：轻量状态/事件监控类应用，包括低功耗订阅（2 MiB/s 数据输出配额，**不足以承载 4 MiB/s 的 `camera.jpeg.v1`**）。
  - `audio-small-v1`：音频/媒体/交互类应用。
  - `perception-small-v1`：视觉/抓拍/视频流、BEV 栅格、深度图与多传感器感知类应用（使用 `camera.jpeg.v1`、H.265 流、`perception.bev_map.v1` 或 `perception.depth.v1` 时推荐选择此档）。
- **Device 共享资源池**：
  - 所有运行中的 Device 共享 **3 GiB 内存硬上限**（无 swap），默认并发上限 **8 个 Device**。
  - 每个 Device 拥有独立隔离环境，任务/线程数上限 **64**；私有持久数据目录 `/data` 上限 **64 MiB**；临时目录 `/tmp` 为 **32 MiB**（计入内存）。
  - 媒体预处理（图片、GIF、转场、视频）在平台独立的隔离媒体进程中完成，无法跨应用访问其他路径。
  - 内存触顶触发系统 OOM 时，系统可能终止池内任意应用且**不会自动重启**；切勿假设 `finally` 在 OOM 时必然执行，重要状态应及时原子落盘至 `runtime.data`。
- **应用包体积与结构上限（`.vbot` 打包与真机安装硬门禁）**：
  - `.vbot` 压缩归档包硬上限 **512 MiB**（打包 `pack-app` 与校验/安装 `validate` 均强制拦截，超限无法打包或安装）。
  - 解压后载荷硬上限 **1 GiB**、文件总数上限 **10,000 个**（含自动生成的 `build/files.json`）、单文件路径长度 ≤ **256 字符**、单元数据文件（`manifest.json` / 索引 / 信封）≤ **1 MiB**。
  - 若应用内嵌模型权重、离线语音或大体积媒体素材，须在设计阶段即核算总体积；开发期可通过 `vpp_dev.py check` 提前预警超限风险。

---

## 3. SDK 接口详细参考与示例代码

### 3.1 运行时、上下文与基础客户端

#### 导入入口

```python
from vbot_app_sdk import AppError, CallContext, Runtime
from vbot_app_sdk.runtime import HttpService, HttpServiceState, read_json
from vbot_app_sdk.broker import Robot, AudioSession, AudioFocusState
from vbot_app_sdk.effects import Operation
from vbot_app_sdk.screen import SlideItem, Transition, ScreenContent, Slideshow, ScreenState
from vbot_app_sdk.video import VideoPlayback, VideoState
from vbot_app_sdk.media_files import UsbVolume, UsbEntry, UsbFileRef, FilePlayback, FilePlaybackState
from vbot_app_sdk import models
from vbot_app_sdk.contracts import tool
from vbot_app_sdk.mcp_server import application, serve
```

#### 核心 API 说明

| 接口 / 属性 | 说明 |
| --- | --- |
| `Runtime.from_env() -> Runtime` | 从环境变量 `VBOT_APP_RUNTIME_CONFIG` 同步加载平台注入配置；缺失抛 `CONFIG_MISSING`，内容或凭据非法抛 `CONFIG_INVALID`。 |
| `Runtime.load(path: Path) -> Runtime` | 从指定配置文件加载（仅用于本地受控测试）。 |
| `runtime.app_id` / `app_version` / `installation_id` / `run_id` / `generation` | 应用标识、版本、安装实例 ID、本次运行 ID（32 位十六进制）与代次。所有会话与句柄均绑定本次 `run_id`。 |
| `runtime.resources` / `runtime.data` / `runtime.temp` | `Path` 对象：`/app/resources`（只读）、`/data`（64 MiB 私有持久目录）、`/tmp`（32 MiB 临时目录）。 |
| `runtime.capabilities: dict` | 平台注入的能力与运行态字典（例如 `capabilities.get("network", {}).get("effective", False)` 用于检查当前运行是否已获联网授权）。 |
| `runtime.services: dict[str, HttpService]` | 公开 HTTP 服务配置，含 `protocol`、`exposure`、`listen_host`、`listen_port`、`base_path`、`instance_id`、`generation`。 |
| `await runtime.ready() -> dict` | 向平台报告就绪（纯 Device 应用及含公开 HTTP 服务的应用必须调用，超时 15 s 报 `APP_NOT_READY`）。 |
| `await runtime.service_state(name: str) -> HttpServiceState` | 查询公开 HTTP 服务在网关的注册状态（需 `services.http.v1` + `services.http.state.v1`）。 |
| `read_json(path: Path, maximum: int) -> dict` | 有界安全 JSON 读取（校验字节上限、拒绝重复 key 和 `NaN`/`Infinity`）。 |
| `CallContext.new()` / `CallContext.from_mcp(meta)` | 创建新调用上下文或解析 MCP 元数据（含 `invocation_id`、可选 `session_id`/`turn_id`/`input_generation`/`call_id`）。 |
| `Robot(runtime)` | 业务总客户端，挂载 `actions`、`expression`、`ear_light`、`motion`、`screen`、`video`、`storage`、`audio`、`camera`、`vision`、`speech`、`battery`、`odometry`、`remote`、`input`、`location`、`system`、`status`、`data`、`streams`。 |
| `await robot.capabilities(ctx) -> dict` | 返回 `api_version`、`features`、`actions`、`expressions`、`ear_light_modes`、`motion_methods`、`display_available`、`display_transitions` 等设备真实支持目录。 |

#### 示例代码：标准启动、原子配置持久化与能力探测

```python
import asyncio
import json
import os
import tempfile
from pathlib import Path

from vbot_app_sdk import CallContext, Runtime
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.runtime import read_json


def load_settings(data_dir: Path) -> dict:
    path = data_dir / "settings.json"
    if not path.exists():
        return {"volume": 80, "theme": "default"}
    return read_json(path, maximum=16 * 1024)


def save_settings_atomic(data_dir: Path, settings: dict) -> None:
    """使用临时文件 + 原子替换写入 /data，避免异常退出破坏配置。"""
    target = data_dir / "settings.json"
    raw = json.dumps(settings, ensure_ascii=False, indent=2).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(prefix=".settings.", dir=str(data_dir))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


async def main() -> None:
    runtime = Runtime.from_env()
    robot = Robot(runtime)

    settings = load_settings(runtime.data)
    caps = await robot.capabilities(CallContext.new())

    print(f"app={runtime.app_id}@{runtime.app_version} run={runtime.run_id}")
    print("features:", caps.get("features", []))
    print("display_available:", caps.get("display_available", False))
    print("actions count:", len(caps.get("actions", [])))
    print("expressions count:", len(caps.get("expressions", [])))
    print("network effective:", runtime.capabilities.get("network", {}).get("effective", False))

    save_settings_atomic(runtime.data, settings)

    # 纯 Device 应用完成初始化后必须显式报告就绪
    await runtime.ready()

    # 保持常驻运行直至收到平台终止信号
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
```

---

### 3.2 机器人动作、表情、耳灯与基础运动控制

> **能力声明**：基础操作需 `robot.operations.v1`；循环动作另需 `robot.operations.loop.v1`；输入打断另需 `input.interrupt.v1`。

#### 接口定义与语义

| 接口 | 参数与规则 | 返回值与语义 |
| --- | --- | --- |
| `await robot.actions.list(context)` | 无额外参数 | `list[dict]`，每项含 `name`、`components`、`light`、`allowed_postures`、`requires_static` |
| `await robot.actions.play(name, task_id, context, *, components="all", repeat_for_ms=None, operation_id=None)` | `components`: `"all"` / `"visual"` / `"motion"`；`repeat_for_ms`: `1..600000` ms（仅受支持的可循环预设且 `components != "visual"`） | `Operation`（受理后立即返回） |
| `await robot.expression.list(context)` | 无额外参数 | `list[dict]`，每项含 `name`（预设名称，与 `catalog/actions.json` 对应） |
| `await robot.expression.show(expression, task_id, context, *, duration_ms=10000, operation_id=None)` | `expression`: 逻辑预设名称 `str`（须来自 `robot.expression.list()`，不接受数字 ID）；`duration_ms`: `1..600000` | `Operation`（展示在系统交互层） |
| `await robot.ear_light.set(task_id, context, *, red, green, blue, brightness=255, speed=1, mode="FIXEDCOLOR", duration_ms=10000, operation_id=None)` | RGB/亮度 `0..255`；`0 < speed <= 10`；`mode`: `FIXEDCOLOR` / `BREATHING` / `GRADIENT` / `FLASHING` / `CIRCLEANDFLASH` / `PULSE`；`duration_ms`: `1..600000` | `Operation` |
| `await robot.motion.stand(task_id, context, *, operation_id=None)` | 触发安全站立 | `Operation` |
| `await robot.motion.lie_down(task_id, context, *, operation_id=None)` | 触发安全趴下 | `Operation` |
| `await robot.motion.head(pitch, yaw, task_id, context, *, duration_ms=1000, operation_id=None)` | 以机器人自身为准，`pitch` 低头为正、抬头为负，`yaw` 左转为正、右转为负。两轴均用弧度，范围 `[-1.57, 1.57]`。`duration_ms` 为 `1..600000` | `Operation` |
| `await op.status()` / `await op.wait(timeout=605)` / `await op.cancel(timeout=8)` | `Operation` 实例方法；`wait` 轮询直至 `completed` 或 `cancelled`，`failed` 抛 `OPERATION_FAILED`，超时抛 `OPERATION_TIMEOUT` | 状态 `dict`（含 `task_id`、`operation_id`、`state`、`error_category`） |
| `await robot.watch_input(task_id, context)` | 将 `task_id` 登记为已接纳麦克风/遥控输入的打断目标（最多等待 5 s 就绪，否则 `INPUT_NOT_READY`） | 输入观测状态 `dict`（含 `ready`、`epoch`、`active`、`error`） |
| `await robot.input_state(context)` | 查询当前输入观测器的 `ready` / `epoch` / `active` | 输入观测状态 `dict` |
| `await robot.cancel_task(task_id, ctx)` | 取消该 `task_id` 下全部动作、表情、耳灯与音频并确认清理；取消后该 `task_id` **永久不可复用** | 含 `state`（`stopped`/`played`/`absent`）、`task_id`、`unreconciled` |

> **关键注意事项**：
> - `motion.head` 的前两个参数依次是 `(pitch, yaw)`。抬头用 `(-0.15, 0.0)`，低头用 `(0.15, 0.0)`，向左看用 `(0.0, 0.15)`，向右看用 `(0.0, -0.15)`，回中用 `(0.0, 0.0)`。面对机器人时，它的左侧在你的右手边。
> - `task_id` 与 `operation_id` 均须为 **32 位小写十六进制字符串**（推荐 `uuid.uuid4().hex`）。同一 `operation_id` 重试时参数必须完全一致，否则报 `REQUEST_CONFLICT`。
> - 取消 `await op.wait()` 的 Python 协程**不会**取消机器人远端动作，必须显式调用 `await op.cancel()` 或 `await robot.cancel_task()`。
> - 仅在用户明确要求且环境安全时触发 `stand()` / `lie_down()`，不要为了播放音频自动起身。
> - `robot.expression.show()` **仅接受预设名称字符串**（须来自 `await robot.expression.list(ctx)`），传入整数或空白字符串会在 SDK 层直接抛出 `BAD_REQUEST`。

#### 默认开放动作与表情目录（22 项）

以下 22 项为默认预装在机器人设备上的动作与表情预设（机器可读目录见 `catalog/actions.json`）。所有项均支持 `components="all" | "motion" | "visual"`、站立静态执行、`repeat_for_ms` 循环，以及同名 `robot.expression.show(name, ...)` 表情展示。运行时仍应与 `await robot.capabilities(ctx)` 取交集。

| 分类 | 预设名称（`name`）与中文含义 |
| --- | --- |
| 正向情绪（5 项） | `PLEASURE`（愉悦）、`EXCITED_B`（兴奋）、`LOVE`（喜爱）、`TRUST`（信任）、`SURPRISE`（惊讶） |
| 负向情绪（9 项） | `DOUBT`（疑惑）、`SAD`（难过）、`WORRY`（担忧）、`NERVOUS`（紧张）、`FEAR`（害怕）、`REGRET`（懊悔）、`DISLIKE`（嫌弃）、`DISPLEASED`（不满）、`SIGN`（叹气） |
| 待机与休息（7 项） | `DEEP_BREATHE`（深呼吸）、`LOW_BREATHE`（轻缓呼吸）、`YAWN`（打哈欠）、`REST`（休息）、`SIT_WITHHEAD`（坐下抬头）、`LOOK_AROUND_B`（环顾四周）、`LIFE_LOOP_GROUP_A`（自然待机 A） |
| 表演类（1 项） | `SING_A`（唱歌） |

#### 单独调用、跨模态自由混搭与随机编排

动作、屏幕表情、耳灯、声音四个通道完全正交，**不需要受限于预设打包**：

- **单独播放肢体动作**：调用 `robot.actions.play(name, task_id, ctx, components="motion")`，仅运行机身与头部动作，不附带默认表情和默认耳灯。
- **跨模态自由混搭**：在同一 `task_id` 下并行启动 `actions.play(action_a, ..., components="motion")` + `expression.show(expr_b, ...)` + `ear_light.set(...)` + `robot.speak(...)` / `robot.audio.play_file(...)`（例如「唱歌动作 + 惊讶表情 + 呼吸青蓝耳灯 + 自定义语音」）。
- **随机组合编排**：从 `await robot.capabilities(ctx)` 返回的 `actions`、`expressions`、`ear_light_modes` 中通过 `random.sample()` / `random.choice()` 抽样，按需顺序串联或并发叠加，并在结束后统一调用 `robot.cancel_task(task_id, CallContext.new())` 释放。

```python
import asyncio
import random
import uuid
from vbot_app_sdk import CallContext
from vbot_app_sdk.broker import Robot


async def run_random_mix(robot: Robot, ctx: CallContext, steps: int = 3) -> list[dict]:
    """从设备可用目录中随机抽样，独立混搭肢体动作、表情与耳灯。"""
    caps = await robot.capabilities(ctx)
    action_names = [item["name"] for item in caps.get("actions", [])]
    expr_names = [item["name"] for item in caps.get("expressions", [])]
    ear_modes = caps.get("ear_light_modes") or ["FIXEDCOLOR"]
    chosen_actions = random.sample(action_names, k=min(steps, len(action_names)))

    timeline = []
    for action_name in chosen_actions:
        task_id = uuid.uuid4().hex
        expr_name = random.choice(expr_names)
        mode = random.choice(ear_modes)
        rgb = (random.randint(40, 255), random.randint(40, 255), random.randint(40, 255))
        try:
            # components="motion" 仅触发肢体+头部动作，表情和耳灯完全自由指定
            op_action = await robot.actions.play(
                action_name, task_id, ctx, components="motion", repeat_for_ms=2500,
            )
            op_expr = await robot.expression.show(expr_name, task_id, ctx, duration_ms=2500)
            op_light = await robot.ear_light.set(
                task_id, ctx, red=rgb[0], green=rgb[1], blue=rgb[2],
                brightness=220, speed=2.0, mode=mode, duration_ms=2500,
            )
            await asyncio.gather(
                op_action.wait(timeout=10),
                op_expr.wait(timeout=10),
                op_light.wait(timeout=10),
            )
            timeline.append({"action": action_name, "expression": expr_name, "mode": mode})
        finally:
            await robot.cancel_task(task_id, CallContext.new())
    return timeline
```

#### 示例代码：组合交互表演、姿态切换与输入打断监测

```python
import asyncio
import uuid
from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot


async def switch_posture(robot: Robot, ctx: CallContext, posture: str) -> dict:
    """在用户明确指令下执行站立或趴下，并等待动作终态。"""
    task_id = uuid.uuid4().hex
    try:
        if posture == "stand":
            op = await robot.motion.stand(task_id, ctx)
        elif posture == "lie_down":
            op = await robot.motion.lie_down(task_id, ctx)
        else:
            raise AppError("INVALID_ARGUMENT", "posture 仅支持 stand 或 lie_down")
        return await op.wait(timeout=30)
    finally:
        await robot.cancel_task(task_id, CallContext.new())


async def run_celebration_show(robot: Robot, ctx: CallContext, duration_ms: int = 8000) -> dict:
    """在同一个 task_id 下编排动作、表情、耳灯与头部运动，并支持输入打断。"""
    task_id = uuid.uuid4().hex
    ops = []
    interrupted = False

    # 1. 先发现设备真实支持的素材
    caps = await robot.capabilities(ctx)
    actions = caps.get("actions", [])
    expressions = caps.get("expressions", [])
    ear_modes = caps.get("ear_light_modes", ["FIXEDCOLOR"])

    # 2. 登记输入打断并记录初始 epoch
    initial_input = await robot.watch_input(task_id, ctx)
    initial_epoch = initial_input.get("epoch")

    async def monitor_interrupt():
        nonlocal interrupted
        while True:
            state = await robot.input_state(CallContext.new())
            if state.get("ready") and state.get("epoch") != initial_epoch:
                interrupted = True
                return
            await asyncio.sleep(0.15)

    watcher = asyncio.create_task(monitor_interrupt())
    try:
        # 3. 启动耳灯（优先使用呼吸灯模式）
        mode = "BREATHING" if "BREATHING" in ear_modes else ear_modes[0]
        ops.append(await robot.ear_light.set(
            task_id, ctx,
            red=49, green=180, blue=255,
            brightness=220, speed=2.0, mode=mode,
            duration_ms=duration_ms,
        ))

        # 4. 启动表情（优先按逻辑名选择）
        if expressions:
            ops.append(await robot.expression.show(
                expressions[0]["name"], task_id, ctx, duration_ms=duration_ms,
            ))

        # 5. 启动动作（尝试循环执行；若预设不支持循环则降级单次执行）
        if actions:
            action_name = actions[0]["name"]
            try:
                ops.append(await robot.actions.play(
                    action_name, task_id, ctx,
                    components="motion", repeat_for_ms=duration_ms,
                ))
            except AppError as err:
                if err.code == "CAPABILITY_UNAVAILABLE":
                    ops.append(await robot.actions.play(
                        action_name, task_id, ctx, components="motion",
                    ))
                else:
                    raise
        else:
            # 无可用动作预设时，让机器人低头 0.15 弧度，左右回中
            ops.append(await robot.motion.head(
                0.15, 0.0, task_id, ctx, duration_ms=1500,
            ))

        # 6. 并发等待操作结束或被用户输入打断
        wait_all = asyncio.gather(*(op.wait(timeout=duration_ms / 1000 + 5) for op in ops),
                                  return_exceptions=True)
        _, pending = await asyncio.wait(
            {watcher, asyncio.ensure_future(wait_all)},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

        return {"task_id": task_id, "interrupted": interrupted, "operations": len(ops)}
    finally:
        watcher.cancel()
        await asyncio.gather(watcher, return_exceptions=True)
        # 7. 无论正常完成、异常还是被打断，统一按 task_id 清理并确认释放
        await robot.cancel_task(task_id, CallContext.new())
```

---

### 3.3 语音合成（TTS）、原始 PCM 流与音频焦点

> **能力声明**：TTS 需 `tts.speak.v1`；原始 PCM 流需 `audio.session.v1`；输出游标需 `audio.position.v1`；焦点事件需 `audio.focus.v1`。

#### 接口定义与契约

| 接口 | 参数与约束 | 返回值 / 行为 |
| --- | --- | --- |
| `await robot.speak(task_id, text, ctx)` | `text`: 1~80 字符且非全空白（无音色/语速/音量参数） | 等待播放完成返回 `{"state": "played", "task_id": ...}`；失败抛 `INTRO_FAILED`（超时 22 s） |
| `await robot.open_audio(task_id, samples, ctx)` | `samples`: 正整数 `1..9600000`（固定 16 kHz / 单声道 / s16LE，最长 600 s）；每 run 同时仅允许 1 个活动会话 | `AudioSession` |
| `await session.write(sequence, pcm)` | `sequence`: 从 `1` 连续递增（`1..30000`）；`pcm`: **严格 640 字节**（320 采样 = 20 ms），末帧不足补 `\x00` | 阻塞等待平台帧接收确认（超时 3 s）；断连不自动重放 |
| `await session.wait_playing()` | 须与 `write()` **并发**调用，不可在首帧发送前顺序阻塞 | 确认扬声器实际开始出声后返回 `None`（超时 6 s） |
| `await session.finish(sequence)` | `sequence` 必须等于实际末帧号 `ceil(samples / 320)` | 等待 `played` 终态并关闭本地连接（超时 8 s） |
| `await session.state()` | 查询平台音频会话事实 | `dict`：含 `state`、`last_received_sequence`、`has_last_played`、`last_played_sequence`、`buffered_frames`、`focus` |
| `await session.focus_state()` / `session.watch_focus()` | 需 `audio.focus.v1`；`watch_focus()` 为异步生成器，直至 `state == "released"` 停止 | `AudioFocusState(run_id, session_id, generation, state, reason, error, position_samples)` |
| `await session.close()` | 仅关闭本地推流连接，**不取消**服务端播放；完整终止请用 `robot.cancel_task` | `None` |

#### 示例代码：开场 TTS + 16 kHz PCM 流式播报（含焦点抢占与续播游标记录）

```python
import asyncio
import math
import uuid
import wave
from pathlib import Path

from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot


async def play_pcm_wav_with_focus(
    robot: Robot,
    wav_path: Path,
    ctx: CallContext,
    intro_text: str | None = None,
    start_sample: int = 0,
) -> dict:
    """播放 16 kHz / 单声道 / s16LE WAV，实时监控音频焦点并在被抢占时记录安全续播位置。"""
    task_id = uuid.uuid4().hex
    session = None
    wait_play_task = None
    focus_task = None
    focus_lost_event = asyncio.Event()
    last_focus = None

    try:
        if intro_text:
            await robot.speak(task_id, intro_text, ctx)

        with wave.open(str(wav_path), "rb") as wf:
            if (wf.getnchannels(), wf.getsampwidth(), wf.getframerate(), wf.getcomptype()) != (1, 2, 16000, "NONE"):
                raise AppError("INVALID_AUDIO", "仅支持 16 kHz / 单声道 / 16-bit PCM WAV")
            total_frames = wf.getnframes()
            if not 0 <= start_sample < total_frames:
                raise AppError("INVALID_POSITION", "start_sample 越界")
            wf.setpos(start_sample)
            remaining_samples = total_frames - start_sample

            session = await robot.open_audio(task_id, remaining_samples, ctx)
            wait_play_task = asyncio.create_task(session.wait_playing())

            async def watch_focus():
                nonlocal last_focus
                async for focus in session.watch_focus():
                    last_focus = focus
                    if focus.state == "released":
                        focus_lost_event.set()
                        return

            focus_task = asyncio.create_task(watch_focus())

            loop = asyncio.get_running_loop()
            t0 = loop.time()
            seq = 0
            expected_last_seq = math.ceil(remaining_samples / 320)

            while not focus_lost_event.is_set():
                chunk = wf.readframes(320)
                if not chunk:
                    break
                # 按 20 ms 节拍平稳送帧，避免瞬间撑爆缓冲
                delay = t0 + seq * 0.02 - loop.time()
                if delay > 0:
                    await asyncio.sleep(delay)
                seq += 1
                await session.write(seq, chunk.ljust(640, b"\x00"))
                if wait_play_task.done():
                    await wait_play_task  # 起播失败及时抛出

            if focus_lost_event.is_set():
                resume_at = (
                    start_sample + last_focus.position_samples
                    if last_focus and last_focus.position_samples is not None
                    else None
                )
                return {
                    "state": "paused_by_focus",
                    "reason": last_focus.reason if last_focus else "focus_lost",
                    "resume_sample": resume_at,
                }

            await wait_play_task
            assert seq == expected_last_seq
            await session.finish(seq)
            return {"state": "played", "task_id": task_id}
    finally:
        for t in (wait_play_task, focus_task):
            if t is not None:
                t.cancel()
                await asyncio.gather(t, return_exceptions=True)
        if session is not None:
            await session.close()
        await robot.cancel_task(task_id, CallContext.new())
```

---

### 3.4 U 盘只读存储访问（`robot.storage.usb`）

> **能力声明**：快照、监听、遍历及将 `UsbFileRef` 交给音视频/屏幕播放需 `storage.usb.read.v1`；应用自身读取文件字节另需 `storage.usb.file_read.v1`。

#### 接口定义与数据模型

| 接口 | 说明 |
| --- | --- |
| `await usb.snapshot() -> UsbVolume` | 查询当前挂载状态：`UsbVolume(state="ready"\|"absent", generation, revision, volume_id, readonly=True)`。 |
| `async for volume in usb.watch()` | 异步迭代：先产出初始快照，随后在插拔、重新挂载或目录修订变化时产出新快照（短暂断连会自动退避重连）。 |
| `async for entry in usb.list_files(volume, *, recursive=False)` | 自动分页枚举目录与常规文件，返回 `UsbEntry(name, path, is_directory, size_bytes, file: UsbFileRef)`，支持 `entry.is_regular_file` 属性；自动排除符号链接与设备节点。 |
| `await usb.read(file: UsbFileRef, *, offset=0, size=32768) -> bytes` | 按字节偏移分片读取（`size` 范围 `1..32768`），返回 `b""` 表示 EOF。 |
| `async for chunk in usb.iter_bytes(file: UsbFileRef)` | 自动流式迭代整个文件内容至 EOF；每次读操作都会重新核验引用并及时释放底层句柄。 |

> **热插拔与错误处理**：拔盘、重插或内容变更后，旧 `UsbFileRef` 或分页游标会抛 `SOURCE_GONE`、`SOURCE_CHANGED` 或 `STALE_CURSOR`。遇到时应丢弃本轮旧索引，重新调用 `snapshot()` 与 `list_files()`。

#### 示例代码：U 盘热插拔监听、建立媒体索引、头部探查与全量读取

```python
import hashlib
from vbot_app_sdk import AppError
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.media_files import UsbEntry, UsbFileRef, UsbVolume

AUDIO_EXTS = {".mp3", ".flac", ".wav"}
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".gif"}
VIDEO_EXTS = {".mp4", ".mov", ".m4v"}


async def scan_media_index(robot: Robot, volume: UsbVolume) -> dict[str, list[UsbEntry]]:
    """递归扫描 U 盘中的音频、图片与视频常规文件。"""
    index: dict[str, list[UsbEntry]] = {"audio": [], "image": [], "video": []}
    if volume.state != "ready":
        return index

    async for entry in robot.storage.usb.list_files(volume, recursive=True):
        if not entry.is_regular_file:
            continue
        suffix = "." + entry.name.rsplit(".", 1)[-1].lower() if "." in entry.name else ""
        if suffix in AUDIO_EXTS:
            index["audio"].append(entry)
        elif suffix in IMAGE_EXTS:
            index["image"].append(entry)
        elif suffix in VIDEO_EXTS:
            index["video"].append(entry)
    return index


async def read_file_header(robot: Robot, file_ref: UsbFileRef, size: int = 64) -> bytes:
    """按指定偏移读取文件头部字节（需声明 storage.usb.file_read.v1）。"""
    return await robot.storage.usb.read(file_ref, offset=0, size=size)


async def sha256_usb_file(robot: Robot, file_ref: UsbFileRef) -> str:
    """流式读取 U 盘文件并计算 SHA-256（需声明 storage.usb.file_read.v1）。"""
    digest = hashlib.sha256()
    async for chunk in robot.storage.usb.iter_bytes(file_ref):
        digest.update(chunk)
    return digest.hexdigest()


async def watch_usb_library(robot: Robot, on_updated) -> None:
    """持续监听 U 盘变化并原子刷新业务媒体库。"""
    usb = robot.storage.usb
    async for volume in usb.watch():
        if volume.state != "ready":
            await on_updated(volume, {"audio": [], "image": [], "video": []})
            continue
        try:
            catalog = await scan_media_index(robot, volume)
            await on_updated(volume, catalog)
        except AppError as err:
            if err.code in {"STALE_CURSOR", "SOURCE_GONE", "SOURCE_CHANGED"}:
                # 扫描期间发生拔插或变更，跳过本轮，等待 watch() 的下一次快照
                continue
            raise
```

---

### 3.5 平台解码音频文件播放与音量控制（`robot.audio`）

> **能力声明**：基础文件播放需 `audio.file.v1`；自动接歌需 `audio.file.continue.v1`；调节文件音量需 `audio.file.volume.v1`；播放 U 盘文件需 `storage.usb.read.v1`。

#### 支持规格与语义

- **来源**：`UsbFileRef`，或位于 `/app/`、`/data/` 下的常规文件路径（`str` 或 `Path`）。
- **格式**：平台按文件内容自动识别 **MP3**、**FLAC**、**WAV**（16 kHz 单声道 PCM16 WAV 直读，其余受支持格式自动在隔离媒体进程中完整转码并缓存；兼容流式写入器 `0xffffffff` 占位长度的 WAV）。单曲最大解码时长 **600 秒**。
- **并发与播放权（Audio Focus）**：
  - 同一 run 同时只允许 **1 个**活动音频文件任务；不同应用可并行准备文件，但全机同一时刻只输出一路 VPP 媒体。
  - 更新的显式 `play_file` / `resume` 会按受理顺序交接播放权，旧任务进入 `state="paused"`、`pause_reason="focus_lost"` 并保留已确认位置，**不会自动续播**。
  - 使用相同 32 位小写十六进制 `playback_id` 与相同来源重试具备幂等性；更换来源报 `REQUEST_CONFLICT`。

#### 接口定义

| 接口 | 说明 |
| --- | --- |
| `await robot.audio.play_file(source, *, playback_id=None) -> FilePlayback` | 受理文件播放，返回句柄（`playback.initial_state` 通常为 `preparing`）。 |
| `await robot.audio.set_file_volume(percent: int) -> int` | 设置本 run 文件播放增益（`0..100` 整数，默认 `100`），立即生效于当前及后续音频/视频音轨，返回已应用的百分比。 |
| `await playback.wait_started(*, timeout=70) -> FilePlaybackState` | 等待平台确认首帧出声（`output_started=True`）；被抢占抛 `AUDIO_FOCUS_LOST`，解码失败抛 `DECODE_FAILED` 等。 |
| `await playback.state() -> FilePlaybackState` | 查询当前快照：`playback_id`、`state`（`preparing`/`playing`/`paused`/`stopping`/`completed`/`stopped`/`failed`/`cleanup_failed`）、`version`、`position_ms`、`duration_ms`、`pending`、`pause_reason`、`focus_generation`、`source_format`、`output_started`、`error` 及 `.terminal` 属性。 |
| `await playback.pause()` / `resume()` / `stop()` | 发起控制并等待 `pending` 收敛后返回 `FilePlaybackState`。 |
| `await playback.seek(position_ms: int)` | 跳转到 `[0, duration_ms]` 内位置（20 ms 帧精度）；暂停中跳转保持暂停；跳至曲末结束本曲。 |
| `await playback.finished() -> FilePlaybackState` | 等待直至终态（`completed`/`stopped`/`failed`）；若清理异常（`cleanup_failed`）抛 `CLEANUP_PENDING`。 |
| `await playback.play_next_if_uninterrupted(source, *, playback_id=None) -> FilePlayback` | 仅当前曲自然结束（`completed`）且期间无更新媒体请求时才接播下一首；否则抛 `NOT_NATURAL_END` 或 `AUDIO_FOCUS_LOST`。 |

#### 示例代码：支持切歌、Seek、音量记忆与自动连播的歌单播放器

```python
import asyncio
import uuid
from pathlib import Path
from vbot_app_sdk import AppError
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.media_files import FilePlayback, UsbFileRef


class PlaylistPlayer:
    def __init__(self, robot: Robot):
        self.robot = robot
        self.current: FilePlayback | None = None
        self._auto_next_task: asyncio.Task | None = None

    async def set_volume(self, percent: int) -> int:
        return await self.robot.audio.set_file_volume(percent)

    async def play_playlist(self, sources: list[str | Path | UsbFileRef], start_index: int = 0) -> FilePlayback:
        """手动切歌：先停止旧曲，再从指定曲目开始播放并挂起后台自动连播。"""
        await self.stop()

        first = await self.robot.audio.play_file(sources[start_index], playback_id=uuid.uuid4().hex)
        self.current = first
        await first.wait_started(timeout=70)

        self._auto_next_task = asyncio.create_task(self._continue_loop(first, sources, start_index + 1))
        return first

    async def _continue_loop(self, previous: FilePlayback, sources: list, next_idx: int) -> None:
        while next_idx < len(sources):
            end_state = await previous.finished()
            if end_state.state != "completed":
                return  # 被手动停止或解码失败，不继续接歌
            try:
                nxt = await previous.play_next_if_uninterrupted(
                    sources[next_idx], playback_id=uuid.uuid4().hex,
                )
            except AppError as err:
                if err.code in {"AUDIO_FOCUS_LOST", "NOT_NATURAL_END"}:
                    return  # 播放权已交出，等待下一次用户显式操作
                raise
            self.current = nxt
            await nxt.wait_started(timeout=70)
            previous = nxt
            next_idx += 1

    async def pause(self):
        return await self.current.pause() if self.current else None

    async def resume(self):
        return await self.current.resume() if self.current else None

    async def seek(self, position_ms: int):
        return await self.current.seek(position_ms) if self.current else None

    async def stop(self) -> None:
        if self._auto_next_task is not None:
            self._auto_next_task.cancel()
            await asyncio.gather(self._auto_next_task, return_exceptions=True)
            self._auto_next_task = None
        if self.current is not None:
            state = await self.current.state()
            if not state.terminal:
                await self.current.stop()
            self.current = None
```

---

### 3.6 屏幕静态图片、GIF 动图、轮播与转场（`robot.screen`）

> **能力声明**：静图展示需 `display.image.v1`；GIF 动图另需 `display.image.animated.v1`；轮播另需 `display.slideshow.v1`；转场另需 `display.transition.v1`；U 盘来源另需 `storage.usb.read.v1`。
> 可选声明时，调用前检查 `(await robot.capabilities(ctx)).get("display_available")`。

#### 规格与限制

- **屏幕输出**：按用户观看方向设计 **854×480 横屏** 画面。设备媒体服务将其转换为 **480×854 JPEG** 面板帧。应用无需预旋转图片。
- **格式与尺寸**：支持 **JPEG / PNG / GIF**（不支持 WebP / HEIC / AVIF / APNG，返回 `IMAGE_UNSUPPORTED`）。
  - 内存 `bytes` 上传：单张 ≤ **8 MiB**，同一 run 并发快照总量 ≤ **32 MiB**。
  - 文件路径（`/app/`、`/data/` 或 `UsbFileRef`）：单文件 ≤ **32 MiB**；解码像素 ≤ **24 MP**。
  - **GIF 动图**：文件 ≤ 32 MiB、画布 ≤ 4096×4096、单轮 ≤ **1000 帧** 且 ≤ **60 s**、帧间隔最小 40 ms（≤ 10 ms 的过密帧按 100 ms 合并）；预处理超时 24 s（`DECODE_TIMEOUT`）。
- **遮挡策略（`on_covered`）**：
  - `"continue"`：被系统表情/告警遮挡时继续走表（`state="showing"`, `display_state="covered"`）。
  - `"pause"`：被遮挡时冻结倒计时，解除遮挡后恢复（`state="paused"`, `display_state="covered"`, `pause_reason="covered"`）。

#### 接口定义

| 接口 / 类 | 参数与说明 |
| --- | --- |
| `SlideItem(source, duration_ms=None)` | 轮播项：`source` 为 `bytes \| str \| Path \| UsbFileRef`；`duration_ms` 可选 `1000..3600000` 整数毫秒或 `"animation"`（按 GIF 一轮时长）。 |
| `Transition(type="none", duration_ms=500, direction=None)` | 转场配置：`type` 为 `"none"` / `"crossfade"` / `"fade_black"` / `"slide"`；`duration_ms` 为 `200..1000`（且轮播中不超过停留间隔一半）；仅 `"slide"` 必填 `direction`（`"left"` / `"right"` / `"up"` / `"down"`）。 |
| `await robot.screen.show_image(source, *, duration_ms=None, fit="contain", background="#000000", on_covered="continue", content_id=None, transition=None, animation="auto") -> ScreenContent` | 展示单张图片或 GIF。`duration_ms`: `None`（随 run 常驻）或 `1000..86400000`；`fit`: `"contain"`/`"cover"`；`background`: `"#RRGGBB"`；`animation`: `"auto"`/`"loop"`/`"once"`/`"still"`。 |
| `await robot.screen.show_slideshow(slides, *, interval_ms=5000, loop=True, shuffle=False, fit="contain", background="#000000", on_covered="continue", content_id=None, transition=None, animation="auto") -> Slideshow` | 展示 1~1000 张图片/GIF 轮播（长列表由 SDK 自动分批暂存）。损坏项会被跳过并计入 `skipped`。 |
| `ScreenContent`: `state()` / `wait_shown(timeout=None)` / `stop()` | 查询 `ScreenState`、等待屏幕真实首帧翻页（未上屏即结束抛 `DISPLAY_NOT_SHOWN`）、停止显示。 |
| `Slideshow`: `pause()` / `resume()` / `next(immediate=False)` / `previous(immediate=False)` / `go_to(index, immediate=False)` / `set_interval(interval_ms)` | 轮播播控（`index` 为原列表 0-based 索引；`set_interval` 从下一张生效）。 |

#### 示例代码：单图展示（含内存字节）与完整轮播播控

```python
import asyncio
from pathlib import Path
from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.screen import SlideItem, Transition


async def show_cover_and_gallery(robot: Robot, resources: Path) -> None:
    caps = await robot.capabilities(CallContext.new())
    if not caps.get("display_available", False):
        raise AppError("CAPABILITY_UNAVAILABLE", "当前设备未启用显示通道")

    # 1. 展示内存中的 PNG 字节（例如动态生成的海报或封面）
    cover_bytes = (resources / "images/cover.png").read_bytes()
    cover = await robot.screen.show_image(
        cover_bytes,
        duration_ms=5000,
        fit="contain",
        background="#101820",
        on_covered="pause",
    )
    shown_state = await cover.wait_shown(timeout=10)
    print(f"封面已翻页上屏: display_state={shown_state.display_state}, remaining_ms={shown_state.remaining_ms}")
    await asyncio.sleep(3)

    # 2. 用带推移转场的混合图片 + GIF 轮播无缝替换当前画面
    transition = (
        Transition(type="slide", duration_ms=500, direction="left")
        if "slide" in caps.get("display_transitions", [])
        else Transition(type="crossfade", duration_ms=500)
    )

    slideshow = await robot.screen.show_slideshow(
        [
            resources / "images/photo_01.jpg",
            SlideItem(resources / "images/photo_02.png", duration_ms=6000),
            SlideItem(resources / "images/mascot.gif", duration_ms="animation"),
        ],
        interval_ms=4000,
        loop=True,
        shuffle=False,
        fit="cover",
        background="#000000",
        on_covered="pause",
        transition=transition,
        animation="once",
    )
    await slideshow.wait_shown(timeout=15)

    # 3. 完整播控演示：下一张 -> 上一张 -> 指定索引 -> 暂停/改间隔/恢复 -> 停止
    await asyncio.sleep(2)
    st = await slideshow.next(immediate=True)
    print(f"下一张: index={st.index}, animated={st.animated}, skipped={st.skipped}")

    await asyncio.sleep(1)
    st = await slideshow.previous(immediate=True)
    print(f"上一张: index={st.index}")

    await asyncio.sleep(1)
    st = await slideshow.go_to(2, immediate=True)
    print(f"跳转至第 3 项: index={st.index}, frame_index={st.frame_index}")

    await slideshow.pause()
    await slideshow.set_interval(8000)
    await slideshow.resume()
    await asyncio.sleep(5)
    await slideshow.stop()
```

---

### 3.7 本地视频文件播放（`robot.video`）

> **能力声明**：需 `video.file.v1`；从 U 盘播放另需 `storage.usb.read.v1`；调节视频音轨音量另需 `audio.file.v1` + `audio.file.volume.v1`。

#### 规格与语义

- **来源**：`/app/`、`/data/` 路径或 `UsbFileRef`（不支持直接传 `bytes`）。
- **编码与时长**：容器支持 **MP4 / MOV / M4V**；视频支持 8-bit 4:2:0 **H.264 / H.265 Main**，最大分辨率 **1920×1080**（竖屏 `1080×1920` 超出高度上限；不应用 MP4 旋转标签），输入最高 **30 fps**、最长 **600 s**，屏幕输出最高 **25 fps**。
- **音轨策略（`audio`）**：
  - `"auto"`：存在 AAC-LC 或 MP3 音轨时开启同步伴音，无音轨或伴音首帧超时 1 s 时回落至屏幕本地时钟。
  - `"off"`：忽略音轨，纯画面播放。
  - `"required"`：必须具备可播放音轨，否则报 `AUDIO_UNSUPPORTED` / `AUDIO_UNAVAILABLE`。
- **互斥规则**：视频同时占用音频和屏幕输出；在同一 run 内切换展示图片前，须先调用 `await video.stop()`。

#### 接口定义

| 接口 | 说明 |
| --- | --- |
| `await robot.video.play_file(source, *, playback_id=None, fit="contain", background="#000000", audio="auto", on_covered="continue") -> VideoPlayback` | 启动本地视频播放。相同 `playback_id` 重试需保持参数完全一致。 |
| `await playback.wait_started(*, timeout=None) -> VideoState` | 等待媒体时钟起播（有声以确认声音输出为准，无声以本地媒体时钟为准），失败抛 `PLAYBACK_NOT_STARTED`。 |
| `await playback.wait_shown(*, timeout=None) -> VideoState` | 等待屏幕首帧实际翻页，失败抛 `DISPLAY_NOT_SHOWN`。 |
| `await playback.state() -> VideoState` | 返回 `playback_id`、`state`、`position_ms`、`duration_ms`、`generation`、`output_started`、`shown`、`has_audio`、`audio_state`、`audio_codec`、`sync`、`pause_reason`、`pending`、`display_state`、`dropped_frames`、`queue_free_frames`、`buffered_until_pts_ms`、`last_presented_pts_ms`、`error`。 |
| `await playback.pause()` / `resume()` / `seek(position_ms)` / `stop()` | 发送控制指令并返回**当时的快照**；可通过轮询 `state().pending is None` 确认控制完全收敛。 |

#### 示例代码：视频播放、首帧确认、Seek 与安全收尾

```python
import asyncio
import uuid
from pathlib import Path
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.video import VideoPlayback, VideoState


async def wait_video_settled(playback: VideoPlayback, timeout: float = 10.0) -> VideoState:
    """等待 pause / resume / seek / stop 的 pending 状态收敛。"""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        st = await playback.state()
        if st.pending is None or st.state in ("completed", "stopped", "failed"):
            return st
        if loop.time() >= deadline:
            return st
        await asyncio.sleep(0.05)


async def play_demo_video(robot: Robot, video_path: Path) -> None:
    playback = await robot.video.play_file(
        video_path,
        playback_id=uuid.uuid4().hex,
        fit="contain",
        background="#000000",
        audio="auto",
        on_covered="pause",
    )
    try:
        # 分别确认起播（媒体时钟/声音）与首帧上屏翻页
        started = await playback.wait_started(timeout=15)
        shown = await playback.wait_shown(timeout=15)
        print(
            f"视频已上屏: duration={shown.duration_ms}ms, "
            f"has_audio={started.has_audio} ({started.audio_codec}), sync={shown.sync}"
        )

        await asyncio.sleep(3)

        # 若时长充足则演示暂停 -> 跳转至 10 秒 -> 恢复
        if shown.duration_ms and shown.duration_ms > 15_000:
            await playback.pause()
            paused = await wait_video_settled(playback)
            print(f"已暂停于 {paused.position_ms}ms (reason={paused.pause_reason})")

            await playback.seek(10_000)
            seeked = await wait_video_settled(playback)
            print(f"已跳转至 {seeked.position_ms}ms (gen={seeked.generation})")

            await playback.resume()
            await wait_video_settled(playback)
            await asyncio.sleep(3)
    finally:
        await playback.stop()
        await wait_video_settled(playback)
```

---

### 3.8 设备只读状态读取与聚合快照（`StateReader`）

> **能力声明**：需基础能力 `device.data.v1` + 对应数据源 Capability。所有数据接口均为**严格只读**，读取状态不会自动启动运动、跟随、测距或传感器。

#### 通用 `StateReader[T]` 与 `TypedSession[T]` 方法

| 方法 | 参数与说明 |
| --- | --- |
| `await reader.get(ctx, *, max_age_ms=2000, timeout_ms=2000) -> models.Sample[T]` | 获取一条足够新鲜的样本（`max_age_ms`: `1..60000` 衡量平台接收时间；`timeout_ms`: `1..5000`）。无数据时抛 `NO_DATA`，超时仍过旧抛 `STALE_DATA`。 |
| `reader.watch(ctx, *, max_hz=None, max_age_ms=2000) -> TypedSession[models.Sample[T]]` | 异步上下文会话，持续推送样本；`max_hz` 须满足 **`0 < max_hz <= 该能力目录上限`**（见下表，允许小数如 `0.2` 表示每 5 秒最多 1 条）。**传入 `<= 0`、非有限数或超过目录上限的值不会自动截断，均会抛出 `AppError("BAD_REQUEST")`。** 省略 `max_hz=None` 时默认使用目录上限。 |
| `TypedSession`: `await session.state()` / `async for ev in session.events()` / `await session.close()` | 查询当前订阅状态、读取独立控制面生命周期事件（如降采样/断流/关闭原因）、显式关闭订阅并释放句柄。 |

> **样本与元数据约定（`models.Sample[T]`）**：
> - `sample.value` 为冻结 dataclass（位于 `vbot_app_sdk.models`），缺失可选字段保持 `None`，不要把 `0` 或空数组等同于健康/有效标志。
> - `sample.metadata`（`SampleMetadata`）包含 `validity`、`source_timestamp_ns`（测量时间）、`source_publish_timestamp_ns`（数据源发布时间）、`host_received_monotonic_ns`（平台单调接收时钟）、`source_clock`、`dropped`（平台累计丢弃数）、`sdk_dropped`、`gap`（是否存在连续性缺口）。**禁止跨时钟源直接相减时间戳。**

#### 已开放的状态读取器列表

| SDK 入口 | 数据源 Capability | `watch(max_hz=...)` 上限 | 返回类型与核心字段 |
| --- | --- | ---: | --- |
| `robot.battery` | `sensor.bms_state.v1` | **10 Hz** | `BatteryState`：`soc_percent`、`soh_percent`、`voltage_mv`、`current_ma`、`remaining_capacity_mah`、`charge_state`（`ChargeState`）、`charge_source`（`NONE`/`PD`/`DOCK`）、`is_charger_connected`、`temperatures_c`、`voltages_single_mv`、`alarm` 等 |
| `robot.odometry` | `navigation.odometry.v1` | **100 Hz** | `Odometry`：`frame_id`、`child_frame_id`、`pose_position`（m）、`pose_orientation`（四元数）、`twist`（`linear` m/s, `angular` rad/s）、`body_position_in_map`、`body_orientation_in_map`、`head_position_in_body`、`head_orientation_in_body` |
| `robot.motion.state` | `motion.state.v1` | **10 Hz** | `MotionState`：由 `posture: Component[PostureState]`、`body: Component[BodyActionStatus]`、`head: Component[HeadStatus]` 组成，各子组件有独立 `status`（如 `ok`/`no_data`/`stale`）与 `metadata` |
| `await robot.status.snapshot(ctx, *, max_age_ms=2000, timeout_ms=2000)` | 上述三项组合 | —（单次快照） | `StatusSnapshot(battery, odometry, motion)`：并行查询三项，每项为 `SnapshotItem(sample, error)`，单项不可用不影响其他两项 |
| `robot.remote.state` | `remote.state.v1` | **20 Hz** | `RemoteState`：`connection: Component[RemoteConnection]`（连接态 `IDLE`/`CONNECTED`/`RANGING`、模式 `BLE`/`ANCHOR`、电量、RSSI）与 `ranging: Component[Ranging]`（距离 m、角度/俯仰度、`pos_confidence` 0~100）。*注：UWB 测距依赖系统跟随/唤回/伴随业务态，读取本接口不会主动开启测距。* |
| `robot.location` | `location.geographic.v1` | **10 Hz** | `Location`：WGS84 `latitude`/`longitude`/`altitude`/`accuracy_m`、`valid`、`source`（`GNSS`/`CELL`/`WIFI`/`CACHE`/`MAP_ANCHOR`）、`fusion_state`、`fix_status`、`source_age_ms`、`yaw_alignment_state` 等 |
| `robot.vision.detections` | `perception.detections2d.v1` | **30 Hz** | `Detections2D`：`detections: tuple[Detection2D, ...]`（`bbox: BBox2D` 像素坐标、`class_id`、`score` 0~1）、`frame_width`、`frame_height`、`timestamp_ns` |

#### 示例代码：聚合状态快照与多传感器低频订阅

```python
import asyncio
from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot


async def print_status_snapshot(robot: Robot) -> None:
    """并行获取电池、里程计与运动姿态快照（单项失败安全隔离）。"""
    snap = await robot.status.snapshot(CallContext.new(), max_age_ms=2000, timeout_ms=2000)

    if snap.battery.sample:
        b = snap.battery.sample.value
        print(f"电池: SOC={b.soc_percent}%, 电压={b.voltage_mv}mV, 充电状态={b.charge_state}")
    else:
        print(f"电池读取失败: {snap.battery.error.code}")

    if snap.odometry.sample:
        p = snap.odometry.sample.value.pose_position
        print(f"里程计位置: x={p.x:.2f}m, y={p.y:.2f}m, z={p.z:.2f}m" if p else "里程计位置为空")

    if snap.motion.sample:
        m = snap.motion.sample.value
        posture = m.posture.value.posture if m.posture.value else None
        mode = m.body.value.mode if m.body.value else None
        print(f"运动状态: posture={posture}({m.posture.status}), body_mode={mode}({m.body.status})")


async def watch_sensors(robot: Robot) -> None:
    """订阅电量、里程计、2D 检测与遥控器测距，并查询一次融合定位。"""
    async def watch_battery():
        async with robot.battery.watch(CallContext.new(), max_hz=0.5) as sub:
            async for sample in sub:
                print(f"[电量] SOC={sample.value.soc_percent}%, charge={sample.value.charge_state}")

    async def watch_odometry():
        async with robot.odometry.watch(CallContext.new(), max_hz=5.0) as sub:
            async for sample in sub:
                p = sample.value.pose_position
                if p:
                    print(f"[里程计] ({p.x:.2f}, {p.y:.2f}, {p.z:.2f})")

    async def watch_vision():
        async with robot.vision.detections.watch(CallContext.new(), max_hz=2.0) as sub:
            async for sample in sub:
                items = sample.value.detections or ()
                labels = [f"{d.class_id}({d.score:.2f})" for d in items if d.class_id]
                print(f"[视觉] 目标数={len(items)}: {', '.join(labels)} (gap={sample.metadata.gap})")

    async def watch_remote():
        async with robot.remote.state.watch(CallContext.new(), max_hz=1.0) as sub:
            async for sample in sub:
                conn = sample.value.connection
                rng = sample.value.ranging
                dist = rng.value.distance_filtered if rng.value else None
                angle = rng.value.angle_filtered if rng.value else None
                print(f"[遥控器] conn={conn.status}, ranging={rng.status}, dist={dist}m, angle={angle}°")

    try:
        loc = await robot.location.get(CallContext.new(), max_age_ms=5000, timeout_ms=2000)
        v = loc.value
        print(f"[定位] source={v.source}, valid={v.valid}, lat={v.latitude}, lon={v.longitude}, acc={v.accuracy_m}m")
    except AppError as err:
        print(f"[定位] 暂不可用: {err.code}")

    await asyncio.gather(watch_battery(), watch_odometry(), watch_vision(), watch_remote())
```

---

### 3.9 设备事件流订阅（`EventReader`）

> **能力声明**：需 `device.data.v1` + 对应事件源 Capability。事件采用有界 FIFO 交付；发生溢出时，后续首条保留记录带 `metadata.gap=True`，`metadata.dropped` 为累计丢弃计数。

| SDK 入口 | 数据源 Capability | 产出模型与核心字段 |
| --- | --- | --- |
| `robot.input.touch.events(ctx)` | `input.touch.v1` | `Sample[TouchEvent]`：`total_count`、`since_boot_count` |
| `robot.input.buttons.events(ctx)` | `input.buttons.v1` | `Sample[ButtonEvent]`：`command: TagInteractionCommand`（`SingleClick` / `DoubleClickOn` / `DoubleClickOff` / `TripleClick` / `Unknown`） |
| `robot.vision.poses.events(ctx)` | `perception.poses.v1` | `Sample[PoseEvent]`：`class_id`、`score`、`bbox_min`/`bbox_max`（3D `Point3D`）、`keypoints: tuple[Keypoint2D, ...]`（**注意：`Keypoint2D.confidence` 是原始 logit，非概率**）。无人时保持静默，不推送空结果。 |
| `robot.speech.events(ctx)` | `speech.events.v1` | `SpeechEvent(kind, event, metadata)`：按 `kind` 区分三类载荷：<br/>- `"wakeup"` -> `WakeupInfo(timestamp_ns, wakeup_source, doa_angle, wakeup_word, user_interaction_context)`<br/>- `"capture"` -> `CaptureEvent(phase, event_time_ns, candidate_id, subject_id, source_key, outcome, reason_code)`<br/>- `"agent_asr"` -> `RecognizedSpeech(text, provider, is_final, admitted, confidence, language, is_reject, reject_reason, mode_epoch, user_interaction_context)` |

#### 示例代码：同时监听触摸、遥控器按键、语音事件与人体姿态

```python
import asyncio
from vbot_app_sdk import CallContext, models
from vbot_app_sdk.broker import Robot


async def listen_all_events(robot: Robot) -> None:
    async def on_touch():
        async with robot.input.touch.events(CallContext.new()) as sub:
            async for sample in sub:
                print(f"[触摸] 开机累计={sample.value.since_boot_count}, gap={sample.metadata.gap}")

    async def on_buttons():
        async with robot.input.buttons.events(CallContext.new()) as sub:
            async for sample in sub:
                cmd = sample.value.command
                print(f"[遥控按键] gesture={cmd}")
                if cmd == models.TagInteractionCommand.DoubleClickOn:
                    print("-> 收到双击开启手势")

    async def on_speech():
        async with robot.speech.events(CallContext.new()) as sub:
            async for ev in sub:
                if ev.kind == "wakeup" and isinstance(ev.event, models.WakeupInfo):
                    print(f"[唤醒] word={ev.event.wakeup_word}, doa={ev.event.doa_angle}°, src={ev.event.wakeup_source}")
                elif ev.kind == "agent_asr" and isinstance(ev.event, models.RecognizedSpeech):
                    if ev.event.is_final and ev.event.admitted:
                        print(f"[ASR] text={ev.event.text!r}, lang={ev.event.language}, conf={ev.event.confidence}")
                elif ev.kind == "capture" and isinstance(ev.event, models.CaptureEvent):
                    print(f"[拾音周期] phase={ev.event.phase}, outcome={ev.event.outcome}")

    async def on_poses():
        async with robot.vision.poses.events(CallContext.new()) as sub:
            async for sample in sub:
                pose = sample.value
                kpts = pose.keypoints or ()
                print(f"[姿态] score={pose.score}, keypoints={len(kpts)}, bbox_min={pose.bbox_min}")

    await asyncio.gather(on_touch(), on_buttons(), on_speech(), on_poses())
```

---

### 3.10 只读设备查询（电机固件版本与相机标定）

> **能力声明**：均需基础能力 `device.data.v1` + 对应查询/标定 Capability。

| 接口 | 数据源 Capability | 返回类型与说明 |
| --- | --- | --- |
| `await robot.system.motor_firmware.get(ctx, *, ids=(), timeout_ms=2000)` | `system.firmware_version.motor.v1` | `MotorFirmwareVersions(success, service_success, status, message, versions: tuple[MotorVersion, ...])`。`ids` 最多 32 个 `0..65535` 整数，空元组查询全部。 |
| `await robot.camera.calibration.get(ctx, *, camera=Camera.LEFT, max_age_ms=2000, timeout_ms=2000)` | `camera.left.calibration.v1` 或 `camera.right.calibration.v1` | `Sample[CameraCalibration]`：含原始标定分辨率 `width`/`height`、畸变模型 `distortion_model`、系数 `d`/`k`/`r`/`p`、`roi`。*注：不做自动缩放或去畸变，也不与抓拍 JPEG 隐式对齐。* |

#### 示例代码：查询电机固件与双目相机标定参数

```python
from vbot_app_sdk import CallContext, models
from vbot_app_sdk.broker import Robot


async def inspect_hardware_info(robot: Robot) -> dict:
    # 1. 查询全部电机固件版本（也可传入 ids=(1, 2, 3) 限定设备 ID）
    fw = await robot.system.motor_firmware.get(CallContext.new(), ids=(), timeout_ms=3000)
    motors = [
        {"id": m.device_id, "name": m.name, "sw": m.sw_version, "hw": m.hw_version}
        for m in fw.versions
    ]

    # 2. 获取左目相机内参标定
    left_cal = await robot.camera.calibration.get(
        CallContext.new(), camera=models.Camera.LEFT, max_age_ms=5000, timeout_ms=2000,
    )
    cal = left_cal.value
    return {
        "motor_query_ok": fw.success and fw.service_success,
        "motor_count": len(motors),
        "motors": motors,
        "left_camera": {
            "width": cal.width,
            "height": cal.height,
            "distortion_model": cal.distortion_model,
            "k": list(cal.k or ()),
            "d": list(cal.d or ()),
        },
    }
```

---

### 3.11 相机抓拍、H.265 视频流、BEV 栅格、校正深度图与音频输入

> **能力声明**：均需基础能力 `device.streams.v1` + 对应媒体流 Capability。使用 `camera.jpeg.v1`、H.265 视频流、`perception.bev_map.v1` 或 `perception.depth.v1` 时，建议将 `limits.resource_profile` 设为 **`perception-small-v1`**。
>
> **相机能力选型指引（JPEG vs H.265）**：
> - **`camera.jpeg.v1`（`capture_jpeg`）适用于拍照类应用**：如按需拍照、定时抓拍、单帧视觉理解/图库保存等低频静图场景（左右相机共用每 run 1 Hz 限频），请勿用于模拟连续视频流。
> - **`camera.{left|right}.video.h265*.v1`（`open_video`）适用于视频类任务**：如实时视频预览/推流、视频录制、高帧率连续视觉分析等场景（需要解码为像素帧时，可按分辨率/带宽需求选择 `full`/`half`/`quarter` 档并配合 `codec.vpu.v1` 硬件解码）。

| SDK 入口 | 数据源 Capability | 返回 / 产出类型 | 核心规格与约束 |
| --- | --- | --- | --- |
| `await robot.camera.capture_jpeg(ctx, *, camera=Camera.LEFT, width=1280, height=720, quality=85, timeout_ms=2000)` | `camera.jpeg.v1` | `models.JpegImage`（自有字节 `payload`、`camera`、`width`、`height`、`capture_timestamp_ns`、`metadata`、`undistorted=False`） | **左右相机共用每 run 1 Hz 限频**（超频抛 `RATE_LIMITED` 并附 `retry_after_ms`）；最大 4 MiB；原始未去畸变 JPEG，实际返回分辨率可能与请求不同。 |
| `robot.camera.open_video(ctx, *, camera=Camera.LEFT, profile="full")` | `camera.{left\|right}.video.h265{.half\|.quarter\|""}.v1` | `ReceiveSession`，迭代得到 `Frame`（借用视图，须在 `async with frame:` 中使用或 `.copy()` 留存） | 原始 H.265 Access Unit 帧流；`profile` 支持 `"full"`（3 MiB/s）、`"half"`（1 MiB/s）、`"quarter"`（512 KiB/s）。 |
| `robot.vision.open_bev_map(ctx, *, max_hz=None)` | `perception.bev_map.v1` | `TypedSession[models.BevMapFrame]`（借用视图，须在 `async with frame:` 内消费或 `.copy()` 留存） | 局部 2D LiDAR BEV 最大占用高度层图（`base_link` 机身系，默认 `128x128` uint8，`encoding="bev-max-z-u8"`）；目录上限 **10 Hz**，支持 `max_hz` 降频。**`0` 仅表示 `[z_min_m, z_max_m]` 高度带内无回波，不代表已验证可通行地面**；建议按 `frame.metadata.source_timestamp_ns` 去重。 |
| `robot.vision.open_depth(ctx, *, max_hz=None)` | `perception.depth.v1` | `TypedSession[models.DepthFrame]`（借用视图，须在 `async with frame:` 内消费或 `.copy()` 留存） | 对齐 `stereo_right` 校正光学系的深度图（`16UC1` 小端序、单位 `mm`，`0` 表示无效值，编码单位不代表精度保证）；宿主自动丢弃大端序帧。目录上限 **10 Hz**，支持 `max_hz` 降频。`camera_calibration` 为 `dict \| None`，缺失或宽高比不匹配时为 `None`，依赖 3D/世界坐标投影的功能须主动降级。 |
| `robot.audio.microphone.open(ctx)` | `audio.microphone.v1` | `TypedSession[AudioFrame]`（借用视图，含 `payload: memoryview`、`format: AudioFormat`、`input_source`、`metadata`） | 16 kHz / s16LE，多通道交错 PCM（含麦克风与参考通道，详见 `frame.format.channel_layout`）；离开 `async with frame:` 即释放缓冲，留存须调用 `frame.copy()`。 |
| `robot.audio.remote.utterances(ctx)` | `audio.remote.utterances.v1` | `TypedSession[RemoteUtterance]`（自有 ADPCM 字节 `payload`、`utterance_id`、`source_interaction_id`、`duration_ms`、`end_reason`、`integrity`、`start_unknown`、`truncated`、`detected_gap`） | 遥控器按键语音：16 kHz ADPCM（每 131 字节编码 256 采样），**单轮上限 30 秒**（超长整轮丢弃并在 `session.events()` 报告 `audio_duration_exceeded`）。使用前请检查 `end_reason` 与 `truncated`。 |

#### `BevMapFrame` 与 `DepthFrame` 数据结构与坐标语义

- **`models.BevMapFrame`**（`perception.bev_map.v1`，512 KiB/s / 1 MiB 突发，目录上限 10 Hz）：
  - **字段**：`payload: memoryview`（行主序 `height * width` 字节 `uint8`）、`metadata: SampleMetadata`、`width`、`height`、`channels`、`resolution_m`、`z_resolution_m`、`x_min_m`、`y_min_m`、`z_min_m`、`z_max_m`、`encoding`（`"bev-max-z-u8"`）、`frame_id`（`"base_link"`）。
  - **坐标与高度解码**：`base_link` 机身坐标系（`+X` 向前、`+Y` 向左、`+Z` 向上），**行号 `row` 索引 `X`，列号 `col` 索引 `Y`**。单元格中心坐标约为 `x = x_min_m + (row + 0.5) * resolution_m`、`y = y_min_m + (col + 0.5) * resolution_m`；像素值 `v > 0` 表示最大占用层索引 `c = v - 1`，对应高度约为 `z_min_m + (v - 0.5) * z_resolution_m`；**`v == 0` 表示该高度带内无 LiDAR 回波（可能是盲区、玻璃或低矮凹坑），不可直接等同于安全可通行地面**。
- **`models.DepthFrame`**（`perception.depth.v1`，3 MiB/s / 4 MiB 突发，目录上限 10 Hz）：
  - **字段**：`payload: memoryview`（行主序 `height * width * 2` 字节，小端序 `uint16`）、`metadata: SampleMetadata`、`width`、`height`、`encoding`（`"16UC1"`）、`unit`（`"mm"`）、`frame_id`、`camera_calibration: dict | None`。
  - **标定与反投影**：当 `camera_calibration` 非 `None` 时，包含 `camera_label`（`"stereo_right"`）、`rectified`（`True`）、参考尺寸 `width`/`height`、`dimension_match`、`scale_x`/`scale_y`、内参 `fx`/`fy`/`cx`/`cy`，以及 `extrinsic_b_c`（`transform_direction: "camera_to_body"`、`equation: "p_body = R_bc * p_cam + t_bc"`、`orientation_wxyz`、`translation_xyz`）。若帧尺寸与标定参考尺寸不同（`dimension_match=False`），须将内参分别乘以 `scale_x`、`scale_y` 后再反投影。
- **降频采样与超限报错规则（`max_hz`）**：
  - `open_bev_map` 与 `open_depth` 均支持降频，合法范围为 **`0 < max_hz <= 10`**（省略 `max_hz=None` 默认使用 10 Hz）。
  - **严格报错、不会自动截断（clamp）**：传入 `<= 0`、非有限数会在 SDK 本地直接抛 `AppError("BAD_REQUEST")`；传入 **超过 `10`（如 `max_hz=15`）** 会在建流进入 `async with` 时由宿主直接拒绝并抛出 `AppError("BAD_REQUEST")`。
  - 宿主按目标周期采样，允许样本比预定时刻早到最多 `1/4` 周期（上限 `25 ms`），上游断流恢复后从下一帧重新计时。
  - H.265 视频流、麦克风 PCM 流与遥控器音频流**不支持** `max_hz` 降频（如需更低带宽请切换 H.265 `profile="half"` / `"quarter"`）。

#### 示例代码：JPEG 限频抓拍、H.265 码流录制、麦克风采音与遥控器语音接收

```python
import asyncio
from pathlib import Path
from vbot_app_sdk import AppError, CallContext, models
from vbot_app_sdk.broker import Robot


async def capture_snapshot_safely(robot: Robot, out_path: Path) -> models.JpegImage:
    """带 RATE_LIMITED 自动退避重试的单帧 JPEG 抓拍。"""
    while True:
        try:
            image = await robot.camera.capture_jpeg(
                CallContext.new(),
                camera=models.Camera.LEFT,
                width=1280,
                height=720,
                quality=85,
                timeout_ms=2000,
            )
            out_path.write_bytes(image.payload)
            print(f"抓拍成功: {image.width}x{image.height}, {len(image.payload)} bytes")
            return image
        except AppError as err:
            if err.code == "RATE_LIMITED" and err.retry_after_ms:
                await asyncio.sleep(err.retry_after_ms / 1000.0)
                continue
            raise


async def record_h265_clip(robot: Robot, out_path: Path, max_frames: int = 120) -> int:
    """打开左目 quarter 档 H.265 实时码流并保存原始裸流。"""
    saved = 0
    with out_path.open("wb") as fp:
        async with robot.camera.open_video(
            CallContext.new(), camera=models.Camera.LEFT, profile="quarter",
        ) as stream:
            async for frame in stream:
                async with frame:
                    # 必须在 async with frame 内消费或显式 copy()
                    fp.write(frame.payload)
                    saved += 1
                    if saved >= max_frames:
                        break
    return saved


async def capture_microphone_pcm(robot: Robot, out_path: Path, target_frames: int = 100) -> dict:
    """采集麦克风 PCM 原始帧并打印通道布局。"""
    count = 0
    fmt = None
    with out_path.open("wb") as fp:
        async with robot.audio.microphone.open(CallContext.new()) as stream:
            async for frame in stream:
                async with frame:
                    if fmt is None:
                        fmt = frame.format
                    fp.write(frame.copy())
                    count += 1
                    if count >= target_frames:
                        break
    return {
        "frames": count,
        "sample_rate_hz": fmt.sample_rate_hz if fmt else None,
        "channels": fmt.channels if fmt else None,
        "layout": list(fmt.channel_layout) if fmt else [],
    }


async def collect_remote_utterances(robot: Robot, out_dir: Path) -> None:
    """持续接收遥控器按键 ADPCM 语音轮次，同时监听丢弃/超长生命周期事件。"""
    async with robot.audio.remote.utterances(CallContext.new()) as stream:
        async def log_lifecycle():
            async for ev in stream.events():
                print(f"[遥控录音生命周期] {dict(ev)}")

        ev_task = asyncio.create_task(log_lifecycle())
        try:
            async for utt in stream:
                print(
                    f"[遥控录音] id={utt.utterance_id}, duration={utt.duration_ms}ms, "
                    f"end_reason={utt.end_reason}, integrity={utt.integrity}, "
                    f"truncated={utt.truncated}, gap={utt.detected_gap}"
                )
                if not utt.truncated and utt.end_reason != "association_error":
                    (out_dir / f"{utt.utterance_id}.adpcm").write_bytes(utt.payload)
        finally:
            ev_task.cancel()
            await asyncio.gather(ev_task, return_exceptions=True)
```

#### 示例代码：接收 BEV 栅格障碍物高度与校正深度图 3D 反投影

```python
import struct
from vbot_app_sdk import CallContext
from vbot_app_sdk.broker import Robot


def _quat_rotate_wxyz(q: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    """用单位四元数 (w, x, y, z) 将相机系点 p 旋转至机身系。"""
    w, x, y, z = q
    px, py, pz = p
    r00 = 1.0 - 2.0 * (y * y + z * z)
    r01 = 2.0 * (x * y - w * z)
    r02 = 2.0 * (x * z + w * y)
    r10 = 2.0 * (x * y + w * z)
    r11 = 1.0 - 2.0 * (x * x + z * z)
    r12 = 2.0 * (y * z - w * x)
    r20 = 2.0 * (x * z - w * y)
    r21 = 2.0 * (y * z + w * x)
    r22 = 1.0 - 2.0 * (x * x + y * y)
    return (
        r00 * px + r01 * py + r02 * pz,
        r10 * px + r11 * py + r12 * pz,
        r20 * px + r21 * py + r22 * pz,
    )


async def scan_front_bev_obstacles(robot: Robot, *, max_frames: int = 5) -> list[dict]:
    """以 5 Hz 接收 BEV 最大高度栅格，按 source_timestamp_ns 去重并统计前方回波。"""
    reports = []
    last_src_ts = None
    async with robot.vision.open_bev_map(CallContext.new(), max_hz=5.0) as stream:
        async for frame in stream:
            async with frame:
                src_ts = frame.metadata.source_timestamp_ns
                if src_ts is not None and src_ts == last_src_ts:
                    continue
                last_src_ts = src_ts

                grid = frame.payload  # 借用 memoryview，须在 async with 内读取
                occupied = 0
                max_z_m = frame.z_min_m
                for row in range(frame.height):
                    x_m = frame.x_min_m + (row + 0.5) * frame.resolution_m
                    if not (0.2 <= x_m <= 2.0):
                        continue
                    row_off = row * frame.width
                    for col in range(frame.width):
                        y_m = frame.y_min_m + (col + 0.5) * frame.resolution_m
                        if abs(y_m) > 0.6:
                            continue
                        level = grid[row_off + col]
                        if level > 0:  # 0 表示高度带内无回波，不等同于可通行地面
                            occupied += 1
                            z_m = frame.z_min_m + (level - 0.5) * frame.z_resolution_m
                            if z_m > max_z_m:
                                max_z_m = z_m

                reports.append({
                    "frame_id": frame.frame_id,
                    "occupied_cells_front": occupied,
                    "max_height_m": round(max_z_m, 3),
                })
                if len(reports) >= max_frames:
                    break
    return reports


async def sample_center_depth_in_body_frame(robot: Robot) -> dict:
    """读取一帧 16UC1 小端序深度图，并在标定可用时投影中心点至 base_link 机身系。"""
    async with robot.vision.open_depth(CallContext.new(), max_hz=5.0) as stream:
        async with await anext(stream) as frame:
            u = frame.width // 2
            v = frame.height // 2
            offset = (v * frame.width + u) * 2
            depth_mm = struct.unpack_from("<H", frame.payload, offset)[0]
            if depth_mm == 0:
                return {"valid": False, "depth_m": None, "point_body": None}

            z_cam = depth_mm / 1000.0
            cal = frame.camera_calibration
            if cal is None:
                # 标定缺失或宽高比不匹配时主动降级，仅返回原始深度距离
                return {"valid": True, "depth_m": z_cam, "point_body": None, "degraded": True}

            sx = float(cal.get("scale_x", 1.0))
            sy = float(cal.get("scale_y", 1.0))
            fx, fy = cal["fx"] * sx, cal["fy"] * sy
            cx, cy = cal["cx"] * sx, cal["cy"] * sy
            p_cam = ((u - cx) * z_cam / fx, (v - cy) * z_cam / fy, z_cam)

            extr = cal["extrinsic_b_c"]
            rot = _quat_rotate_wxyz(extr["orientation_wxyz"], p_cam)
            tx, ty, tz = extr["translation_xyz"]
            p_body = (round(rot[0] + tx, 4), round(rot[1] + ty, 4), round(rot[2] + tz, 4))
            return {"valid": True, "depth_m": z_cam, "point_body": p_body, "degraded": False}
```

---

### 3.12 通用数据目录、查询与二进制流（`robot.data` / `robot.streams`）

> **适用场景**：动态发现本应用已声明的能力、查询数据元信息（单位/坐标系/时间戳语义/速率上限）、查看运行期带宽与丢帧诊断，或按能力 ID 编程。常规业务仍建议优先使用 3.8–3.11 节的强类型入口。

| 接口 | 说明 |
| --- | --- |
| `await robot.data.discover(ctx)` | 列出本应用已声明且平台支持的全部数据能力清单。 |
| `await robot.data.describe(capability, ctx)` | 返回指定能力的操作集、字段单位、坐标系、时间戳语义、溢出策略与速率上限。 |
| `await robot.data.diagnostics(ctx)` | 获取本 run 的数据接收统计、延迟分布与带宽配额诊断。 |
| `await robot.data.get(capability, ctx, *, max_age_ms=2000, timeout_ms=2000) -> data.Sample` | 无类型（`Record` 字典视图）获取已登记状态样本。 |
| `await robot.data.query(capability, arguments, ctx, *, timeout_ms=2000) -> dict` | 无类型发起已登记只读查询。 |
| `robot.data.subscribe(capability, ctx, *, max_hz=None, max_age_ms=2000, delivery=None) -> ReceiveSession` | 创建通用状态/事件接收会话（`max_hz` 须遵守下表约束，超限或对非 `latest` 能力降频抛 `BAD_REQUEST`）。 |
| `robot.streams.open(capability, ctx, *, profile=None, max_hz=None) -> ReceiveSession` | 创建通用有界二进制媒体接收会话（提供 `state()`、`events()`、`close()`；仅 `perception.bev_map.v1` / `perception.depth.v1` 支持 `max_hz` 降频）。 |

#### `max_hz` 参数全量限制与防错规则

> **硬性红线（不会静默截断）**：
> 1. **`<= 0`、非有限数（`NaN`/`Inf`）或非数字**：高层接口（`watch`、`open_bev_map`、`open_depth`）在调用当下即抛出 `AppError("BAD_REQUEST")`；底层接口（`data.subscribe`、`streams.open`）在建流时由宿主抛 `AppError("BAD_REQUEST")`。
> 2. **超过能力目录上限（`max_hz > cap.max_hz`）**：**平台不会自动截断（clamp）到上限**，而是直接拒绝建流并抛出 `AppError("BAD_REQUEST")`。如不确定目标设备上限，可省略 `max_hz=None`（默认取目录上限）或先调用 `await robot.data.describe(cap, ctx)` 读取 `limits["max_hz"]`。
> 3. **不支持降频的数据源（非 `latest` 交付模式）**：事件流（`input.touch.v1`、`input.buttons.v1`、`perception.poses.v1`、`speech.events.v1`）、H.265 编码链（`camera.*.video.h265*.v1`）、麦克风（`audio.microphone.v1`）与遥控器语音（`audio.remote.utterances.v1`）**禁止降频**——在底层 `data.subscribe` / `streams.open` 传入任意不等于目录上限的 `max_hz`（即使小于上限）都会抛出 `AppError("BAD_REQUEST")`，请始终保持 `max_hz=None`。
> 4. **与 `teleop` 的 `limits.max_hz` 区分**：`robot.teleop.v1` 的 `limits.max_hz`（默认 `50 Hz`，范围 `10–50 Hz`）是平台下发的只读限额，而非入参；实际调用 `teleop.set()` 超频时抛出 `AppError("RATE_LIMITED")`，使用 `teleop.move_for()` 会自动按授予上限放慢节拍。
> 5. **开发阶段自动拦截**：`python3 tools/cli/vpp_dev.py check` 会静态扫描字面量 `max_hz=...` 越界调用；本地仿真器 `simulator/mock_runtime` 与真机一致，对超限或非法降频直接抛出 `BAD_REQUEST`。

| 可降频 Capability（`delivery="latest"`） | 对应 SDK 入口 | 合法 `max_hz` 范围 |
| --- | --- | --- |
| `navigation.odometry.v1` | `robot.odometry.watch(ctx, max_hz=...)` | `(0, 100]` Hz |
| `perception.detections2d.v1` | `robot.vision.detections.watch(ctx, max_hz=...)` | `(0, 30]` Hz |
| `remote.state.v1` | `robot.remote.state.watch(ctx, max_hz=...)` | `(0, 20]` Hz |
| `sensor.bms_state.v1` | `robot.battery.watch(ctx, max_hz=...)` | `(0, 10]` Hz |
| `motion.state.v1` | `robot.motion.state.watch(ctx, max_hz=...)` | `(0, 10]` Hz |
| `location.geographic.v1` | `robot.location.watch(ctx, max_hz=...)` | `(0, 10]` Hz |
| `perception.bev_map.v1` | `robot.vision.open_bev_map(ctx, max_hz=...)` | `(0, 10]` Hz |
| `perception.depth.v1` | `robot.vision.open_depth(ctx, max_hz=...)` | `(0, 10]` Hz |
| `camera.left.calibration.v1` / `camera.right.calibration.v1` | `robot.data.subscribe(..., max_hz=...)` | `(0, 2]` Hz |

#### 示例代码：运行时动态发现与诊断检查

```python
from vbot_app_sdk import CallContext
from vbot_app_sdk.broker import Robot


async def inspect_data_catalog(robot: Robot) -> dict:
    ctx = CallContext.new()
    catalog = await robot.data.discover(ctx)
    descriptions = {}
    for item in catalog.get("capabilities", []):
        cap_id = item["id"] if isinstance(item, dict) else item
        descriptions[cap_id] = await robot.data.describe(cap_id, CallContext.new())
    diag = await robot.data.diagnostics(CallContext.new())
    return {"catalog": catalog, "descriptions": descriptions, "diagnostics": diag}
```

---

### 3.13 发布 Agent MCP 工具服务与 Skill 协作

> **适用形态**：`Device + Agent`（声明 `components.agent.skills` 与 `components.agent.internal_mcp`，并在 `device/requirements.lock` 中写入 `mcp==1.30.0`）。

#### 接口定义

| 接口 | 说明 |
| --- | --- |
| `tool(name, description, properties=None, required=None) -> dict` | 生成封闭对象 Schema（`additionalProperties: false`）的 MCP 工具定义。工具名须匹配 `[a-z][a-z0-9_-]{0,47}`，单应用最多 64 个工具。若需返回校验，可在返回的 dict 中补充 `"outputSchema": {"type": "object", ...}`。 |
| `application(runtime, tools, handlers, *, on_shutdown=None) -> ASGIApp` | 构建带 Bearer 凭据鉴权、拒绝浏览器 `Origin`、JSON Schema 入/出参校验与 `StreamableHTTP` 传输（最多 16 会话、空闲 300 s、请求体 ≤ 64 KiB）的 ASGI 应用。 |
| `serve(runtime, tools, handlers, *, on_shutdown=None) -> None` | 同步启动服务并在 `runtime.mcp_host:runtime.mcp_port` 监听。**不要在已运行的事件循环内重复调用 `serve()`**（双服务场景请见 3.14 节）。 |

> **关键约定**：
> - `contracts/mcp-tools.json` 中的 `tools` 列表必须与运行时传入 `serve()` / `application()` 的工具定义保持完全一致。
> - 处理函数签名为 `handler(arguments: dict, ctx: CallContext) -> dict`（同步或 `async`），正常返回 JSON object（`isError=false`），业务错误抛出 `AppError`（`isError=true`）。
> - **短响应原则**：耗时超过数秒的表演/播放/采样应放入 `asyncio.create_task` 后台执行，工具调用尽快返回任务 ID 和初始状态，并配合独立的状态/停止工具与 `on_shutdown` 清理钩子。

#### 示例代码：完整的 MCP 工具应用 + 契约文件 + `SKILL.md`

**1）`device/main.py`**：

```python
import asyncio
import uuid
from vbot_app_sdk import AppError, CallContext, Runtime
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.contracts import tool
from vbot_app_sdk.mcp_server import serve

TOOLS = [
    tool(
        "alert_start",
        "点亮耳灯并播报一条简短提醒语，立即返回任务状态。",
        properties={
            "message": {"type": "string", "minLength": 1, "maxLength": 80},
            "color": {"type": "string", "enum": ["blue", "green", "amber"]},
            "duration_ms": {"type": "integer", "minimum": 1000, "maximum": 60000},
        },
        required=["message"],
    ),
    tool("alert_status", "查询当前提醒任务的状态。"),
    tool("alert_stop", "立即停止当前提醒任务并释放耳灯与音频资源。"),
]

COLORS = {"blue": (40, 140, 255), "green": (40, 220, 120), "amber": (255, 170, 30)}


class AlertApp:
    def __init__(self, robot: Robot):
        self.robot = robot
        self.task_id: str | None = None
        self.state = "idle"
        self.last_error: dict | None = None
        self._bg_task: asyncio.Task | None = None

    async def start(self, arguments: dict, ctx: CallContext) -> dict:
        await self.stop({}, CallContext.new())
        task_id = uuid.uuid4().hex
        self.task_id = task_id
        self.state = "running"
        self.last_error = None
        rgb = COLORS[arguments.get("color", "blue")]
        duration_ms = arguments.get("duration_ms", 8000)

        async def run():
            try:
                light_op = await self.robot.ear_light.set(
                    task_id, ctx,
                    red=rgb[0], green=rgb[1], blue=rgb[2],
                    mode="BREATHING", duration_ms=duration_ms,
                )
                await self.robot.speak(task_id, arguments["message"], ctx)
                await light_op.wait(timeout=duration_ms / 1000 + 5)
                self.state = "completed"
            except asyncio.CancelledError:
                self.state = "stopped"
                raise
            except AppError as err:
                self.state = "failed"
                self.last_error = err.result()
            finally:
                await self.robot.cancel_task(task_id, CallContext.new())

        self._bg_task = asyncio.create_task(run())
        return {"task_id": task_id, "state": self.state}

    async def status(self, arguments: dict, ctx: CallContext) -> dict:
        return {"task_id": self.task_id, "state": self.state, "error": self.last_error}

    async def stop(self, arguments: dict, ctx: CallContext) -> dict:
        if self._bg_task is not None:
            self._bg_task.cancel()
            await asyncio.gather(self._bg_task, return_exceptions=True)
            self._bg_task = None
        if self.task_id is not None:
            await self.robot.cancel_task(self.task_id, CallContext.new())
        self.state = "stopped"
        return {"task_id": self.task_id, "state": self.state}

    async def shutdown(self) -> None:
        await self.stop({}, CallContext.new())


def main() -> None:
    runtime = Runtime.from_env()
    app = AlertApp(Robot(runtime))
    serve(
        runtime,
        TOOLS,
        {"alert_start": app.start, "alert_status": app.status, "alert_stop": app.stop},
        on_shutdown=app.shutdown,
    )


if __name__ == "__main__":
    main()
```

**2）`contracts/mcp-tools.json`**（与 `TOOLS` 保持完全一致）：

```json
{
  "tools": [
    {
      "name": "alert_start",
      "description": "点亮耳灯并播报一条简短提醒语，立即返回任务状态。",
      "inputSchema": {
        "type": "object",
        "properties": {
          "message": { "type": "string", "minLength": 1, "maxLength": 80 },
          "color": { "type": "string", "enum": ["blue", "green", "amber"] },
          "duration_ms": { "type": "integer", "minimum": 1000, "maximum": 60000 }
        },
        "required": ["message"],
        "additionalProperties": false
      }
    },
    {
      "name": "alert_status",
      "description": "查询当前提醒任务的状态。",
      "inputSchema": {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": false
      }
    },
    {
      "name": "alert_stop",
      "description": "立即停止当前提醒任务并释放耳灯与音频资源。",
      "inputSchema": {
        "type": "object",
        "properties": {},
        "required": [],
        "additionalProperties": false
      }
    }
  ]
}
```

**3）`agent/skills/alert-helper/SKILL.md`**（注意 `name` 必须与目录名完全一致，且与工具映射合并后不得超过 64 KiB）：

```markdown
---
name: alert-helper
description: 当用户要求机器人用耳灯和语音做简短提醒、查询提醒状态或停止提醒时使用。
---

当用户发起提醒请求时，调用本实例的 `alert_start` 工具，传入简短的 `message`（不超过 80 字）和可选颜色。
由于工具会自行语音播报，助手无需再重复朗读相同提醒内容。
用户询问进展时调用 `alert_status`，用户要求停止时调用 `alert_stop`。
```

---

### 3.14 公开 LAN HTTP Web 服务入口（`services.http.v1`）

> **能力声明**：公开 Web 服务需 `services.http.v1`；查询路由注册状态另需 `services.http.state.v1`。每个 App 最多声明 **1 个公开 HTTP 服务**（可与 1 个内部 MCP 共存）。

#### 访问方式、前后端命名规范与启动时序约定

1. **统一服务名与访问地址**：
   - 在 `manifest.json` 的 `services` 中，公开 LAN HTTP 服务**统一建议命名为 `"web"`**，使外部访问地址保持一致：`http://<设备局域网地址>:9080/apps/<app_id>/web/`（`vpp_dev.py check` 会对非 `"web"` 命名给出提示）。
   - 设备网关会自动剥离 `base_path`（`/apps/<app_id>/web`）前缀并转发至应用监听地址，因此后端路由一律按根路径 `/` 编写。
2. **前后端路由与静态资源统一规范**：
   - **前端入口页面**：统一挂载在 `GET /`（同时作为网关就绪探活端点，须返回 `< 500` 的 HTTP 状态码）。
   - **前端静态资源**：统一挂载在 `/assets/*`（如 `/assets/app.js`、`/assets/style.css`），页面内引用须写相对路径 `./assets/...`。
   - **后端业务 API / SSE**：统一挂载在 `/api/*`（如 `GET /api/status`、`POST /api/<action>`、`GET /api/events`），前端请求须写相对路径 `./api/...` 或基于 `base_path` 动态拼接。
   - **禁止前端硬编码绝对根路径**：严禁在 HTML/JS/CSS 中写 `fetch("/api/...")`、`EventSource("/api/...")`、`href="/api/..."` 或 `src="/assets/..."`，否则浏览器会直接请求 `:9080/api/...` 导致 `404`（`vpp_dev.py check` 已在开发阶段静态拦截此类写法）。
3. **严格启动顺序**：先绑定 `runtime.services["web"].listen_host:listen_port` -> 再调用 `await runtime.ready()` -> 网关随后探测 `GET /`（须返回 `< 500` 的 HTTP 状态码）后开放转发。**即使应用同时提供内部 MCP，只要声明了公开 HTTP，就必须调用 `runtime.ready()`。**
4. **防过期实例校验**：后端在 `GET /api/status` 等状态快照中返回 `instance_id`（即 `runtime.run_id`），前端所有写操作（`POST`/`PUT`/`PATCH`/`DELETE`）请求头携带 `X-VPP-Instance`；若应用重启导致 `instance_id` 不匹配，返回 `409 STALE_INSTANCE` 提示页面刷新。

#### 示例代码：同时提供公开 LAN Web 控制台与可选内部 MCP 的双服务模板

```python
import asyncio
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from vbot_app_sdk import CallContext, Runtime
from vbot_app_sdk.broker import Robot
from vbot_app_sdk.mcp_server import application as mcp_application


def build_web_app(runtime: Runtime, robot: Robot, service_name: str) -> Starlette:
    svc = runtime.services[service_name]

    async def index(_request: Request):
        return HTMLResponse(
            f"<h1>{runtime.app_id}</h1>"
            f"<p>instance={svc.instance_id}, base_path={svc.base_path}</p>"
        )

    async def api_status(_request: Request):
        snap = await robot.status.snapshot(CallContext.new())
        soc = snap.battery.sample.value.soc_percent if snap.battery.sample else None
        route_state = await runtime.service_state(service_name)
        return JSONResponse({
            "instance_id": svc.instance_id,
            "route_state": route_state.state,
            "battery_soc": soc,
        })

    async def api_action(request: Request):
        if request.headers.get("x-vpp-instance") != svc.instance_id:
            return JSONResponse({"code": "STALE_INSTANCE", "message": "页面已过期，请刷新"}, status_code=409)
        body = await request.json()
        return JSONResponse({"accepted": True, "action": body.get("action")}, status_code=202)

    return Starlette(routes=[
        Route("/", index, methods=["GET"]),
        Route("/api/status", api_status, methods=["GET"]),
        Route("/api/action", api_action, methods=["POST"]),
    ])


async def run_servers(tools=None, handlers=None, on_shutdown=None) -> None:
    runtime = Runtime.from_env()
    robot = Robot(runtime)

    service_name = next(iter(runtime.services))
    svc = runtime.services[service_name]
    web_app = build_web_app(runtime, robot, service_name)

    servers = [
        uvicorn.Server(uvicorn.Config(
            web_app, host=svc.listen_host, port=svc.listen_port,
            access_log=False, log_level="warning",
        ))
    ]

    # 如果清单同时声明了内部 MCP，在同一事件循环中并行拉起 MCP 服务
    if runtime.mcp_port and tools and handlers:
        mcp_asgi = mcp_application(runtime, tools, handlers, on_shutdown=on_shutdown)
        servers.append(uvicorn.Server(uvicorn.Config(
            mcp_asgi, host=runtime.mcp_host, port=runtime.mcp_port,
            access_log=False, log_level="warning",
        )))

    tasks = [asyncio.create_task(s.serve()) for s in servers]

    # 等待所有服务完成套接字绑定后再通知平台就绪
    while not all(s.started for s in servers):
        await asyncio.sleep(0.05)

    await runtime.ready()
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    asyncio.run(run_servers())
```

---

### 3.15 IPv4 出站联网（`network.internet.v1`）

- **使用方式**：在清单的 `required_capabilities` 或 `optional_capabilities` 声明 `network.internet.v1` 后，可直接在沙箱中使用 Python 标准库（`urllib`、`socket`）或预装 `httpx` 发起 IPv4 TCP/UDP 出站请求。
- **授权判定**：平台支持该能力不代表本次运行必然联网成功（例如设备联网策略关闭或地址配额不足）。**务必读取 `runtime.capabilities.get("network", {}).get("effective", False)`** 判断当前 run 是否获得有效联网授权；失败原因见 `network.reason`（如 `NETWORK_DISABLED`、`NETWORK_UNAVAILABLE`、`NO_NETWORK_SLOT`）。
- **安全与路由边界**：
  - 沙箱自动注入系统 DNS 与只读系统 CA 证书（已配置 `SSL_CERT_FILE`），请**保持 TLS 证书验证开启**。
  - 出站沿用设备默认无线/蜂窝网络路由；链路切换可能中断长连接，应用须配置超时并按业务幂等规则重连。
  - 沙箱隔离本机内部地址、其他应用沙箱及链路本地地址；仅支持 IPv4 TCP/UDP 出站，不支持 IPv6、原始套接字、广播/组播或自定义外网入站监听端口。

#### 示例代码：带离线降级与超时控制的异步 HTTPS 请求（基于预装 `httpx`）

```python
import httpx
from vbot_app_sdk import Runtime


async def fetch_remote_json(runtime: Runtime, url: str) -> dict | None:
    network_info = runtime.capabilities.get("network", {})
    if not network_info.get("effective", False):
        # 可选联网能力降级：记录错误码并走离线逻辑
        print(f"离线模式运行，network.reason={network_info.get('reason')}")
        return None

    timeout = httpx.Timeout(connect=5.0, read=10.0, write=5.0, pool=5.0)
    # 保持 verify=True，自动使用沙箱注入的 SSL_CERT_FILE
    async with httpx.AsyncClient(timeout=timeout, verify=True, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return resp.json()
```

---

### 3.16 硬件 VPU 编解码直通（`codec.vpu.v1`）

> **能力声明**：在清单的 `required_capabilities` 或 `optional_capabilities` 中声明 `codec.vpu.v1`；若需对相机实时视频流进行硬件解码，请同时声明 `device.streams.v1` 与对应的 `camera.{left|right}.video.h265[.half|.quarter].v1`，并建议将 `limits.resource_profile` 设为 `perception-small-v1`。

#### 能力机制与官方接口参考

平台不封装闭源编解码 SDK，而是通过 `codec.vpu.v1` 将硬件编解码能力安全直通给应用沙箱：

- **沙箱暴露的硬件与运行库**（能力可用时由平台自动配置只读挂载、设备组权限与动态库搜索路径，应用包**无需**自带闭源厂商库）：
  - 设备节点：`/dev/vpu`、`/dev/ion`
  - 动态库（位于 `/usr/hobot/lib`）：`libmultimedia`、`libhbmem`、`libalog`
  - 编解码固件目录：`/usr/hobot/lib/firmware/libmm`
- **原生辅助程序机制**：应用主入口仍为 Python（`components.device.entry`），可在 `components.device.executables` 中声明最多 16 个位于 `device/` 下的 **AArch64 小端 ELF** 原生程序；安装时平台自动赋予 `0555` 可执行权限，Python 入口通过 `asyncio.create_subprocess_exec("/app/device/...", ...)` 启动并通过管道/共享内存交互。
- **地瓜 S100 硬件 Codec 官方 API 文档**（`hb_mm_mc_*` 全量结构体、错误码、编码/解码通道参数与示例）：
  - 中文文档：https://developer.d-robotics.cc/rdk_s_doc/Advanced_development/multimedia_development/S100/codec
  - English API Reference：https://developer.d-robotics.cc/rdk_s_doc/en/Advanced_development/multimedia_development/S100/codec
- **启动与降级语义**：声明为 `required_capabilities` 时，若设备镜像缺少 VPU/ION 设备节点或厂商库则启动失败；声明为 `optional_capabilities` 且不可用时，应用可正常启动并走软件/降级逻辑（沙箱不挂载硬件）。

#### 完整实现示例：实时接收 H.265 视频流并调用 S100 VPU 硬件解码

以下示例完整演示从清单声明、C 原生硬解程序编译，到 Python 主程序接收 `robot.camera.open_video` 码流并在 `stream_epoch` 变化时重建解码器的全流程。

**第 1 步：`manifest.json` 声明**

```json
{
  "spec_version": "1.0.0",
  "app_id": "vpu-h265-demo",
  "version": "1.0.0",
  "display": {
    "name": "硬件 VPU 解码示例",
    "description": "接收相机 H.265 实时码流并通过地瓜 S100 VPU 硬件解码为 NV12"
  },
  "components": {
    "device": {
      "target": "s100",
      "runtime": "python",
      "entry": "device/main.py",
      "dependencies": "device/requirements.lock",
      "executables": [
        "device/codec_decode"
      ]
    }
  },
  "compatibility": {
    "runtime_profile": "python310-s100-v1",
    "required_capabilities": [
      "codec.vpu.v1",
      "device.streams.v1",
      "camera.left.video.h265.quarter.v1"
    ]
  },
  "limits": {
    "resource_profile": "perception-small-v1"
  },
  "data": {
    "schema_version": 1,
    "private_directory": true
  }
}
```

**第 2 步：编写 C 原生硬件解码辅助程序（`device/codec_decode.c`）**

```c
#include <arpa/inet.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "hb_media_codec.h"

static int check(int rc, const char* op) {
  if (rc) fprintf(stderr, "%s failed: %d\n", op, rc);
  return rc;
}

int main(void) {
  setbuf(stdout, NULL);
  media_codec_context_t context = {0};
  int initialized = 0, started = 0, failed = 0, frames = 0;
  unsigned width = 0, height = 0;
  uint64_t checksum = 0;

  if (check(hb_mm_mc_get_default_context(MEDIA_CODEC_ID_H265, 0, &context), "defaults")) return 2;
  if (check(hb_mm_mc_initialize(&context), "initialize")) return 2;
  initialized = 1;

  context.video_dec_params.feed_mode = MC_FEEDING_MODE_FRAME_SIZE;
  context.video_dec_params.pix_fmt = MC_PIXEL_FORMAT_NV12;
  context.video_dec_params.bitstream_buf_size = 2 * 1024 * 1024;
  context.video_dec_params.bitstream_buf_count = 3;
  context.video_dec_params.frame_buf_count = 5;

  if (check(hb_mm_mc_configure(&context), "configure")) { failed = 1; goto done; }
  mc_av_codec_startup_params_t startup = {0};
  if (check(hb_mm_mc_start(&context, &startup), "start")) { failed = 1; goto done; }
  started = 1;

  for (;;) {
    uint32_t wire = 0;
    if (fread(&wire, 1, 4, stdin) != 4) break;
    uint32_t size = ntohl(wire);
    if (size == 0 || size > 2 * 1024 * 1024) { failed = 1; break; }

    media_codec_buffer_t input = {0};
    if (check(hb_mm_mc_dequeue_input_buffer(&context, &input, 3000), "dequeue_input")) { failed = 1; break; }
    if (input.vstream_buf.size < size || fread(input.vstream_buf.vir_ptr, 1, size, stdin) != size) {
      failed = 1;
      break;
    }
    input.vstream_buf.size = size;
    if (check(hb_mm_mc_queue_input_buffer(&context, &input, 100), "queue_input")) { failed = 1; break; }

    media_codec_buffer_t output = {0};
    media_codec_output_buffer_info_t info = {0};
    if (hb_mm_mc_dequeue_output_buffer(&context, &output, &info, 150) == 0) {
      if (output.vframe_buf.vir_ptr[0] && output.vframe_buf.size &&
          output.vframe_buf.width > 0 && output.vframe_buf.height > 0) {
        ++frames;
        width = output.vframe_buf.width;
        height = output.vframe_buf.height;
        // 此处可消费 NV12 亮度/色度平面（output.vframe_buf.vir_ptr[0]/[1]）
        for (unsigned i = 0; i < output.vframe_buf.size; i += 4096) {
          checksum = checksum * 33 + output.vframe_buf.vir_ptr[0][i];
        }
      }
      // 必须归还每一个已取出的输出缓冲区，避免 VPU 缓冲池耗尽
      if (check(hb_mm_mc_queue_output_buffer(&context, &output, 100), "queue_output")) { failed = 1; break; }
    }
  }

done:
  if (started) check(hb_mm_mc_stop(&context), "stop");
  if (initialized) check(hb_mm_mc_release(&context), "release");
  printf("{\"decoded_frames\":%d,\"width\":%u,\"height\":%u,\"luma_checksum\":%llu,\"failed\":%s}\n",
         frames, width, height, (unsigned long long)checksum, failed ? "true" : "false");
  return failed ? 1 : 0;
}
```

**第 3 步：编译为 AArch64 ELF 可执行文件**

```bash
gcc -O2 -I/usr/hobot/include device/codec_decode.c \
  -L/usr/hobot/lib -lmultimedia -o device/codec_decode
```

**第 4 步：Python 主入口喂流与 `stream_epoch` 重建（`device/main.py`）**

```python
import asyncio
import json
import struct
from vbot_app_sdk import CallContext, Runtime, models
from vbot_app_sdk.broker import Robot


async def decode_h265_stream(robot: Robot, max_frames: int = 120) -> list[dict]:
    process = None
    stdout_task = stderr_task = None
    segments: list[dict] = []
    current_epoch = None

    async def start_decoder():
        nonlocal process, stdout_task, stderr_task
        process = await asyncio.create_subprocess_exec(
            "/app/device/codec_decode",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_task = asyncio.create_task(process.stdout.read())
        stderr_task = asyncio.create_task(process.stderr.read())

    async def finish_decoder():
        nonlocal process
        if process is None:
            return
        process.stdin.close()
        try:
            await process.stdin.wait_closed()
        except (ConnectionError, BrokenPipeError):
            pass
        await asyncio.wait_for(process.wait(), timeout=15)
        stdout, stderr = await stdout_task, await stderr_task
        text = stdout.decode(errors="replace")
        summary_line = next(
            (line for line in reversed(text.splitlines()) if line.startswith('{"decoded_frames"')),
            '{"decoded_frames":0,"failed":true}',
        )
        entry = json.loads(summary_line)
        entry.update(returncode=process.returncode, epoch=current_epoch, stderr=stderr.decode(errors="replace")[-1024:])
        segments.append(entry)
        process = None

    try:
        async with robot.camera.open_video(
            CallContext.new(), camera=models.Camera.LEFT, profile="quarter",
        ) as stream:
            for _ in range(max_frames):
                frame = await anext(stream)
                async with frame:
                    # 码流 epoch 变化说明上游曾中断恢复，须重建解码器丢弃旧状态
                    if frame.metadata.stream_epoch != current_epoch:
                        await finish_decoder()
                        current_epoch = frame.metadata.stream_epoch
                        await start_decoder()
                    process.stdin.write(struct.pack("!I", len(frame.payload)) + frame.payload)
                    await process.stdin.drain()
        await finish_decoder()
        return segments
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
        if stdout_task and stderr_task:
            await asyncio.gather(stdout_task, stderr_task, return_exceptions=True)


async def main() -> None:
    runtime = Runtime.from_env()
    robot = Robot(runtime)
    await runtime.ready()

    segments = await decode_h265_stream(robot, max_frames=120)
    (runtime.data / "decode_result.json").write_text(
        json.dumps({"segments": segments}, indent=2), encoding="utf-8",
    )
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
```

> **硬件编解码开发注意事项**：
> - 原生子进程与 Python 主进程共享同一应用沙箱隔离边界与任务数配额（上限 64）。
> - 应用全权负责缓冲区归还（`hb_mm_mc_queue_output_buffer`）、退出释放（`hb_mm_mc_stop` / `hb_mm_mc_release`）以及 `stream_epoch` 变更后的解码器重建。
> - VPU 硬件通道与 ION 连续内存属于设备共享驱动资源，不计入普通进程内存配额，高并发编解码前应在目标设备上实测通道占用与资源回收。

---

### 3.17 遥控输入（`robot.teleop.v1`）

> **能力声明**：在 `compatibility.required_capabilities` 或 `compatibility.optional_capabilities` 中声明 `robot.teleop.v1`。该能力独立于 Agent / MCP，可在纯 Device 或 Device + Agent 应用中直接使用；语音 Agent 场景下应由应用通过已声明的 MCP 工具与 Skill 封装调用。

#### 接口定义与契约

| 接口 | 参数与约束 | 返回值 / 行为 |
| --- | --- | --- |
| `robot.teleop.session(task_id, ctx)` | `task_id`: 32 位小写十六进制任务 ID；`ctx`: `CallContext` | 返回 `TeleopSession` 异步上下文管理器。申请**不会**自动起身，也不接受自定义速度上限参数；归一化摇杆范围固定为 `hypot(vx, vy) <= 1.0`、`|wz| <= 1.0`，默认帧率上限 **50 Hz**（突发 `burst=2`，可由设备配置在 `10–50 Hz` 下调）；无总会话时长上限。 |
| `await teleop.set(*, vx=0.0, vy=0.0, wz=0.0)` | 归一化摇杆量（`[-1.0, 1.0]`，非 m/s 或 rad/s），遵循机身右手系（`base_link`）：`vx` 前正后负、`vy` 左正右负、`wz` 逆时针左转正/顺时针右转负；须为有限数值且 `hypot(vx, vy) <= 1.0`、`|wz| <= 1.0`；绝对值 `< 0.12` 自动按死区归零 | 返回 `{"status": "ACCEPTED_LOCAL", "sequence": int}`（仅表示本地通道校验并接受，不代表远端已采纳或机器人已产生实际位移）；超频直接抛 `RATE_LIMITED`，不排队缓存。 |
| `await teleop.move_for(*, vx=0.0, vy=0.0, wz=0.0, duration_ms)` | `duration_ms`: 正整数毫秒，调用方控制持续时长 | 默认约 20 Hz 连续发送（若授予 `max_hz` 更低则自动放慢节拍），到期或协程被取消时自动发送零帧停止。 |
| `await teleop.stop()` | 无参数 | 发送零帧 `(0.0, 0.0, 0.0)` 并保留会话，返回 `{"status": "ACCEPTED_LOCAL", "sequence": int}`。从非零态切回零帧的首条停止帧豁免限频，连续重复零帧仍受 `max_hz` 限制。 |
| `await teleop.state()` | 无参数 | 返回 `{"teleop_id", "phase" ("PENDING"|"ACTIVE"|"ENDED"), "reason", "last_seq", "limits": {"max_hz": float}}`。不表示机器人当前正在移动或已物理停稳。 |
| `await teleop.release()` | 无参数 | 串行关闭会话并尽力释放通道（`async with` 退出时自动调用）。 |

#### 姿态准入、仲裁互斥与超时机制

- **姿态准入**：申请及每帧发送均要求机器人处于有效站立就绪态（`STANDING` 且非恢复/急停态），否则返回 `POSTURE_NOT_READY`；SDK 不会自动发起站立，如需起身请先通过 `robot.motion.stand(...)` 完成并确认。
- **单权威仲裁与互斥**：
  - 同一 run 内遥控会话（申请中或 `ACTIVE`）与身体动作（`actions.play` 含运动、`motion.stand` / `lie_down`）互斥；头部控制（`motion.head`）、表情、耳灯与只读数据读取不受影响。
  - 手机 App 或物理遥控手柄接管时，系统会立即终止 VPP 遥控会话（`TELEOP_PREEMPTED`，`reason="manual_override"`），松手后**不会**自动恢复 VPP 控制权，应用须显式重新申请新会话。
  - 线速度由机端按当前速度档位自动缩放（与本机手柄一致），转向保持固定比例。
- **保活、超时与积压边界**：
  - 接收端按本机单调时钟计时：最后一条有效帧到达 **200 ms** 后自动将 VPP 来源输出归零；连续 **1 s** 无有效帧自动结束会话（`command_timeout`）；连续 **30 s** 仅收到零值帧则以 `idle_timeout` 释放（任意有效非零帧重置空闲计时）。
  - SDK 后台每 **250 ms** 检查一次，仅当应用最近 200 ms 未调用 `set()` 时自动补发零帧保活，**绝不重发非零指令**。
  - 序号仅保证有序性，不提供跨时钟新鲜度校验，也不保证从调用 `stop()` 到机器人物理完全停稳的硬实时上界。
- **常见错误码**：`CAPABILITY_NOT_DECLARED`、`CAPABILITY_UNAVAILABLE`、`TELEOP_BUSY`、`POSTURE_NOT_READY`、`BAD_REQUEST`、`BAD_FRAME`、`RATE_LIMITED`、`TELEOP_PREEMPTED`、`TELEOP_ENDED`、`TASK_CANCELLED`、`RUN_REVOKED`。

#### 完整示例：站立检查后执行可控遥控移动并处理人工接管

```python
import uuid
from vbot_app_sdk import AppError, CallContext
from vbot_app_sdk.broker import Robot


async def teleop_walk_demo(robot: Robot) -> dict:
    task_id = uuid.uuid4().hex
    ctx = CallContext.new()
    try:
        async with robot.teleop.session(task_id, ctx) as teleop:
            # 1. 前进 1 秒（归一化 0.5，非 m/s）
            await teleop.move_for(vx=0.5, duration_ms=1000)
            # 2. 原地左转 600 ms
            await teleop.move_for(wz=0.4, duration_ms=600)
            # 3. 显式发零帧并查询状态
            await teleop.stop()
            return await teleop.state()
    except AppError as exc:
        if exc.code == "TELEOP_PREEMPTED":
            return {"ok": False, "status": "preempted_by_manual_controller"}
        if exc.code == "POSTURE_NOT_READY":
            return {"ok": False, "status": "robot_must_be_standing_first"}
        raise
```

---

### 3.18 时区与低功耗

**时间调度**无需声明能力。在支持此功能的设备上，Device 应用默认使用设备本地时间。设备更改时区后，重启应用即可使用新时区。本地时区不可用时默认使用 UTC。指定城市需要设备提供对应的时区数据，找不到时 `ZoneInfo` 会抛出 `ZoneInfoNotFoundError`。

```python
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

now = datetime.now(timezone.utc)
local_time = now.astimezone()
london_time = now.astimezone(ZoneInfo("Europe/London"))
```

升级时检查旧应用的定时任务和按日统计。原先按 UTC 分日的逻辑应显式使用 UTC。对本地时间手动加过时差的代码应移除重复偏移。

**低功耗状态**需要 `device.data.v1` 和 `system.power_state.v1`。按需读取快照可用 `sample = await robot.data.get("system.power_state.v1", ctx)`，布尔值在 `sample.value.in_power_saving`。快照可能复用 `max_age_ms` 内的缓存（默认 2000 ms）。该能力不支持 `data.query`。

持续监测使用 `robot.system.watch_power_saving()`。准备、进入、保持和退出低功耗期间均为 `True`，恢复正常后为 `False`。订阅从下一条有效状态开始，正常每秒收到一次布尔值，状态切换时可能额外收到更新。重复心跳不代表模式改变。用首帧初始化采样策略，正常接收期间只处理变化。

等待首帧、处于低功耗或状态未知时暂停采样。示例连续 3 秒未收到状态就重新订阅。开始处理首帧后，断流或取消监测会触发 `on_change(None)`。监测任务会等待暂停回调和订阅清理都完成后再退出。如果回调写入有界队列，请在监测任务退出前保持消费，避免阻塞回调。SDK 只推送布尔值。仅在 `saving is False` 且传感器返回新的有效数据后恢复采样。

```python
import asyncio

async def monitor_power(robot, on_change):
    async def finish(frame, previous):
        frame.cancel()
        try:
            if previous is not None:
                await on_change(None)
        finally:
            await asyncio.gather(frame, return_exceptions=True)

    while True:
        previous = None
        async with robot.system.watch_power_saving() as states:
            try:
                while True:
                    # Python 3.10 下收帧与取消同时发生时，仍响应取消。
                    frame = asyncio.create_task(anext(states))
                    done, _ = await asyncio.wait({frame}, timeout=3)
                    if not done:
                        break
                    saving = frame.result()
                    if saving != previous:
                        previous = saving
                        await on_change(saving)
            finally:
                closing = asyncio.create_task(finish(frame, previous))
                try:
                    await asyncio.shield(closing)
                except asyncio.CancelledError:
                    await closing
                    raise
```

订阅使用有界队列，处理函数应尽快返回。请勿传入 `max_hz`。退出 `async with` 时自动释放订阅。其他订阅异常交给调用方处理。

**切换低功耗**需要独立的 `system.power_control.v1`。仅在用户明确操作且现场安全时调用 `await robot.system.set_power_saving(enabled)`。参数必须是布尔值，`True` 请求进入，`False` 请求退出。进入可能触发自动趴下。返回 `None` 表示请求已受理。如需确认结果，请同时声明订阅权限。请求受理后可重新订阅，避免误用切换前的缓存或排队数据。退出时等到 `False`，再等待目标传感器的新有效数据。设备拒绝时返回 `POWER_CONTROL_REJECTED`，调用失败时返回 `POWER_CONTROL_FAILED`，等待超时可能返回 `POWER_CONTROL_TIMEOUT`。遇到 `BROKER_UNAVAILABLE` 时，`retryable` 为 `False`。超时或应答丢失时先确认状态，请勿自动重试。

见[可独立使用的时区、传感器采样和开关示例](../../recipes/11-timezone-and-power/README.zh-CN.md)。

## 4. 超时约定、错误码与工程最佳实践

### 4.1 SDK 默认超时总表

| 接口类别 | SDK 默认超时 | 超时后的处理建议 |
| --- | --- | --- |
| `runtime.ready` / `service_state` / `robot.capabilities` / `input_state` | 5 s | 不伪造成功；`ready()` 超时会导致启动失败（`APP_NOT_READY`） |
| `watch_input` | 单次请求 5 s，就绪轮询上限 5 s | 超时抛 `INPUT_NOT_READY`，勿跳过打断检查 |
| 动作/表情/耳灯/姿态启动、`Operation.status` / `wait` / `cancel` | 5 s / 5 s / 默认 605 s / 默认 8 s | 启动超时时先保留 `operation_id` 查询状态再决定取消或重试 |
| `robot.speak` / `open_audio` / `cancel_task` | 22 s / 30 s / 8 s | 禁止盲目重播；先确认当前任务终态与清理完成 |
| `AudioSession`: `write` / `wait_playing` / `state` / `finish` | 3 s / 6 s / 5 s / 8 s | `write` 失败关闭连接且不自动重放帧，需经 `cancel_task` 清理后用新任务续播 |
| `FilePlayback`: `play_file` / 控制指令 / 控制收敛 / `wait_started` | 5 s / 10 s / 15 s / 默认 70 s | 先查 `playback.state()` 对账再决策 |
| `UsbStorage`: `snapshot` / `read` / `list_files` | 5 s / 5 s / 10 s | `watch()` 对 `BROKER_UNAVAILABLE` 会自动退避重连 |
| `system.set_power_saving` | SDK 3 s | 超时后通过订阅确认状态，不自动重发 |
| `DeviceData`: `get` / `query` | `timeout_ms / 1000 + 1` s（`timeout_ms` 上限 5000） | 区分 `NO_DATA`、`STALE_DATA` 与 `SOURCE_UNAVAILABLE` |

### 4.2 常见错误码速查表

| 类别 | 典型 `AppError.code` | 含义与处理策略 |
| --- | --- | --- |
| **配置与上下文** | `CONFIG_MISSING`、`CONFIG_INVALID`、`INVALID_CONTEXT` | 核对运行环境与平台启动方式；不要手工伪造运行配置 |
| **能力与配额** | `CAPABILITY_NOT_DECLARED`、`CAPABILITY_UNAVAILABLE`、`RESOURCE_EXHAUSTED`、`BUSY`、`RATE_LIMITED`、`NO_NETWORK_SLOT` | 核对清单声明与前置依赖；可选能力做功能隐藏/降级；`RATE_LIMITED` 按 `retry_after_ms` 等待 |
| **参数与协议** | `BAD_REQUEST`、`INVALID_ARGUMENT`、`INVALID_POSITION`、`INVALID_DURATION`、`INVALID_INTERVAL`、`INVALID_TRANSITION`、`INVALID_VOLUME`、`UNSUPPORTED_PROFILE`、`REQUEST_TOO_LARGE`、`DATA_PROTOCOL` | 检查参数范围、类型、JSON Schema 或数据结构投影 |
| **低功耗开关** | `POWER_CONTROL_REJECTED`、`POWER_CONTROL_FAILED`、`POWER_CONTROL_TIMEOUT` | 设备拒绝、调用失败或等待超时。确认实际功耗状态后再决定下一步。 |
| **所有权与幂等** | `REQUEST_CONFLICT`、`TASK_CANCELLED`、`RUN_REVOKED`、`FOREIGN_OPERATION`、`FOREIGN_SESSION`、`OPERATION_EXPIRED` | 同 ID 重试不得改参数；已取消 `task_id` 不可复用，新业务生成新 ID |
| **U 盘与文件源** | `SOURCE_GONE`、`SOURCE_CHANGED`、`STALE_CURSOR`、`INVALID_PATH` | 废弃旧 `UsbFileRef` 与扫描游标，重新 `snapshot()` + `list_files()` |
| **音频播放** | `INVALID_AUDIO`、`DECODE_FAILED`、`DECODE_TIMEOUT`、`AUDIO_DURATION_EXCEEDED`、`AUDIO_FOCUS_LOST`、`NOT_NATURAL_END`、`PLAYBACK_NOT_STARTED`、`PLAYBACK_TIMEOUT`、`AUDIO_NOT_PLAYING`、`AUDIO_SEQUENCE`、`AUDIO_TERMINAL` | 区分素材损坏、超长（>600s）与焦点被抢占；被抢占后等待用户显式续播 |
| **屏幕与视频** | `IMAGE_UNSUPPORTED`、`IMAGE_TOO_LARGE`、`IMAGE_UPLOAD_FAILED`、`IMAGE_NOT_STAGED`、`SLIDESHOW_EMPTY`、`DISPLAY_NOT_SHOWN`、`DISPLAY_TIMEOUT`、`DISPLAY_UNAVAILABLE`、`VIDEO_UNSUPPORTED`、`VIDEO_DURATION_EXCEEDED`、`AUDIO_UNSUPPORTED`、`AUDIO_UNAVAILABLE` | 核对素材格式、大小、编码规格（≤1080p@30fps）及显示服务状态 |
| **设备数据与流** | `NO_DATA`、`STALE_DATA`、`SOURCE_UNAVAILABLE`、`EVENT_CHANNEL_LOST`、`STREAM_CLOSED` | 数据源尚未发布、样本超时或连接中断；按业务需要重新打开订阅会话 |
| **清理与通信** | `BROKER_UNAVAILABLE`、`CLEANUP_PENDING` | 不可宣称资源已释放；先查询实际状态并等待清理确认 |

### 4.3 核心工程最佳实践

1. **严格持有业务身份键**：同一段表演/播报共享一个 `task_id`；每次新点播/展示/操作意图生成新的 `playback_id` / `content_id` / `operation_id`，仅在同一意图重试时复用。
2. **先停本地生产者，再取消远端资源**：停止 PCM 推流、轮询协程或后台状态机后，再调用 `cancel_task` / `stop()`，并在 `on_shutdown` 中执行同一条清理路径。
3. **不要阻塞 `asyncio` 事件循环**：避免在 `async` 函数中调用 `time.sleep` 或阻塞式 I/O（阻塞调用使用 `await asyncio.to_thread(...)`）。
4. **切勿吞掉 `asyncio.CancelledError`**：清理资源后应重新抛出，保证任务与连接优雅退出。
5. **正确解读数据有效性**：区分 `None`（缺失）、`0`（合法数值）、`stale`（过旧）与空数组（如 0 个检测目标）；不要跨不同时钟源相减时间戳。

---

## 5. 使用 SDK 从零开发、构建与部署完整 VPP 应用

本章结合 `vbot-vpp-studio` 仓库提供的 SDK、工具链、模板、本地仿真器以及 GitHub Releases 分发的离线依赖与 SDK 安装包，完整演示从开发机环境搭建、创建新工程、静态检查与本地仿真测试、打包校验 `.vbot`，到上传设备安装、运行验证与版本升级的全过程。

### 5.1 准备开发环境与安装 SDK

在 Windows、Linux 或 macOS 源码仓库先运行 `python vpp.py doctor`，再运行 `python vpp.py verify apps/<app_id>`。详见 [Agent 指引](../agents/README.zh-CN.md)。Windows x64 也可使用 [Studio 离线包](../windows.zh-CN.md)，将 `python vpp.py` 换成 `.\vpp.exe`。以下是 Linux x86_64 离线安装步骤。

离线安装示例环境：**Ubuntu 22.04（x86_64）+ CPython 3.10**。为保持 Git 仓库轻量，二进制安装包（`vbot_app_sdk-1.0.0-py3-none-any.whl` 与全部 30 个与设备运行库版本一致的离线依赖 `vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz`）统一发布在 **Releases（`v1.0.0`）** 中（同步镜像至腾讯 CNB），下载后可在断网环境完成隔离安装：

```bash
# 1. 安装基础系统工具（可选 libflac8 / libzstd1 用于音频/资源压缩打包）
sudo apt-get update
sudo apt-get install -y python3.10 python3.10-venv libflac8 libzstd1

# 2. 进入仓库根目录，下载 SDK 与离线依赖包（二选一）
#    - 腾讯 CNB 国内镜像：https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0
#    - GitHub Release：  https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0
cd vbot-vpp-studio
mkdir -p sdk/dist sdk/wheels
# 方式 A：中国大陆推荐从腾讯 CNB 镜像下载
for f in vbot_app_sdk-1.0.0-py3-none-any.whl vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz SHA256SUMS.txt; do
  curl -fSL "https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.0.0/${f}" -o "sdk/dist/${f}"
done
# 方式 B：或从 GitHub Release 下载
# gh release download v1.0.0 -R VitaDynamics/vbot-vpp-studio -D sdk/dist \
#   -p 'vbot_app_sdk-1.0.0-py3-none-any.whl' \
#   -p 'vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz' \
#   -p 'SHA256SUMS.txt'
(cd sdk/dist && sha256sum -c SHA256SUMS.txt)
tar -xzf sdk/dist/vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz -C sdk/wheels

# 3. 创建隔离虚拟环境并离线安装依赖与 vbot_app_sdk
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links ./sdk/wheels --require-hashes -r ./sdk/requirements-dev.lock
python -m pip install --no-index --no-deps ./sdk/dist/vbot_app_sdk-1.0.0-py3-none-any.whl

# 4. 环境自检（确认 ok=true 且 sdk / mcp / starlette / uvicorn / httpx 版本匹配）
python tools/cli/vpp_dev.py doctor
```

> **提示**：
> - 若仅执行静态检查与打包校验（`tools/packager/vpp.py` 或 `vpp_dev.py check` / `pack-app` / `validate`），仅需 Python 3.10+ 标准库即可运行，无需安装第三方依赖。
> - 跨平台源码依赖使用 `sdk/requirements-studio.lock`，下列示例中的 `python3 tools/cli/vpp_dev.py` 可替换为 `python vpp.py`。

仓库核心目录结构如下：

```text
vbot-vpp-studio/
  AGENTS.md / CLAUDE.md                                # 多 Coding Agent 入口与工作纪律
  skills/                                              # Agent 任务工作流 Skills
  catalog/ & schemas/                                  # 机器可读能力目录、SDK 签名索引与 JSON Schema
  sdk/
    README.md                                          # Release 资产下载与安装说明
    python/vbot_app_sdk/                               # VPP 1.0.0 完整 Python SDK 源码（供阅读与对照）
    requirements-dev.lock                              # 依赖哈希锁定文件（对应 Release 离线 wheels）
    dist/ & wheels/                                    # 本地解压目录（.gitignore 忽略，由 Release 下载填入）
  tools/
    cli/vpp_dev.py                                     # 一站式开发工具（doctor/new-app/check/sim/pack-app/validate/test）
    checkers/app_checker.py                            # 静态能力与契约检查器
    packager/                                          # 零依赖 .vbot 打包与校验器（vpp.py/package.py/capability_rules.py/resource_codec.py）
  simulator/
    mock_runtime/                                      # 协议级本地仿真引擎（MockVppHost / SimAppProcess）
    fixtures/                                          # 标准仿真测试素材（WAV/JPEG/GIF）
  templates/                                           # 四类标准工程模板
    agent-mcp-app/                                     # 模板 1：Device + Agent（内部 MCP + Skill + 机器人交互）
    device-web-app/                                    # 模板 2：纯 Device（公开 LAN Web + 状态监控）
    skill-only-app/                                    # 模板 3：纯 Agent（Skill-only 内容包）
    vpu-codec-app/                                     # 模板 4：相机 H.265 + S100 硬件 VPU 解码模板
  recipes/                                             # 按能力域拆分的 9 个原子参考范例
  tests/                                               # 仓库自动化测试套件
```

### 5.2 从模板初始化独立工程

`tools/cli/vpp_dev.py new-app` 支持按四类官方模板一键生成规范工程，并自动替换 `app_id`、Skill 目录名、Frontmatter `name` 与服务名称：

```bash
# 方式 A：创建 Device + Agent 互动应用（含内部 MCP + Skill）
python tools/cli/vpp_dev.py new-app my-assistant --template agent-mcp-app --output apps/my-assistant

# 方式 B：创建纯 Device 局域网 Web 控制应用
python tools/cli/vpp_dev.py new-app my-dashboard --template device-web-app --output apps/my-dashboard

# 方式 C：创建纯 Agent（Skill-only）对话编排包
python tools/cli/vpp_dev.py new-app my-skill --template skill-only-app --output apps/my-skill

# 方式 D：创建 S100 硬件 VPU H.265 解码应用
python tools/cli/vpp_dev.py new-app my-vpu-app --template vpu-codec-app --output apps/my-vpu-app
```

以 `apps/my-assistant` 为例，生成后的标准工程目录如下：

```text
apps/my-assistant/
  manifest.json                            # 应用清单（VPP 1.0.0）
  device/
    main.py                                # 应用入口：Runtime.from_env() + Robot + 业务逻辑
    requirements.lock                      # 声明 internal_mcp 时为 mcp==1.30.0，否则留空
  contracts/
    mcp-tools.json                         # MCP 工具契约（须与 device/main.py 中的 TOOLS 一致）
  agent/
    skills/my-assistant/SKILL.md           # 语音助手调用指引（name 须与目录末段一致）
  resources/
    about.json                             # 只读资源目录（运行时通过 runtime.resources 读取）
```

### 5.3 静态检查、本地仿真验证与打包校验 `.vbot`

1. **编辑业务**：
   - 在 `manifest.json` 中按第 2.2 / 2.4 节声明实际用到的 `required_capabilities` / `optional_capabilities` 与 `limits.resource_profile`。
   - 在 `device/main.py` 中参考第 3 章与 `recipes/` 编写业务逻辑、状态机与 `on_shutdown` 清理逻辑；若新增 MCP 工具，请同步更新 `contracts/mcp-tools.json` 与 `SKILL.md`。
   - 需要随包携带的图片、音频、静态网页等只读素材放入 `resources/`，运行时通过 `runtime.resources / "..."` 读取。
2. **静态门禁与本地仿真测试**：

```bash
# 1. 静态检查（校验清单、依赖、SDK 能力漏配、Skill 与 MCP 契约）
python tools/cli/vpp_dev.py check apps/my-assistant

# 2. 在本地 simulator/mock_runtime 中直接运行未经修改的应用并调用 MCP 工具验证
python tools/cli/vpp_dev.py sim apps/my-assistant --call app_info --arguments '{}'

# 3. 运行仓库全量离线测试套件（含 MockVppHost 协议测试）
python tools/cli/vpp_dev.py test
```

3. **打包与校验 `.vbot`**：

```bash
# 打包生成 .vbot（可选 --resource-compression: none | auto | flac | zstd | zip）
python tools/cli/vpp_dev.py pack-app apps/my-assistant --output dist/my-assistant-1.0.0.vbot

# 本地严格校验（确认输出 ok=true 后再传到设备）
python tools/cli/vpp_dev.py validate dist/my-assistant-1.0.0.vbot
sha256sum dist/my-assistant-1.0.0.vbot
```

> **打包规范与资源压缩说明**：
> - `.vbot` 包最大 **512 MiB**，解压后载荷最大 **1 GiB**、最多 **10,000 个文件**，单文件路径 ≤ 256 字符。
> - 仅允许顶级目录：`manifest.json`、`device/`、`agent/`、`contracts/`、`resources/`、`config/`、`build/`；自动拒绝软链接、`.env`、`runtime.json`、`mcp-credential`、私钥、`__pycache__` 及 `*.pyc`。
> - 压缩策略：`none`（默认，仅外层 DEFLATE）、`auto`（可无损变小的 PCM16 WAV 自动用 FLAC，其余保持原样）、`flac`（PCM16 WAV 无损压缩）、`zstd`（通用高压缩）、`zip`（逐资源压缩）。也支持直接运行零依赖独立打包器 `python3 tools/packager/vpp.py pack --resource-codecs codecs.json` 指定逐文件混合策略。

### 5.4 上传到设备、安装运行与验收

> **适用设备范围说明（`MAX` / `DEV` / `EDU`）**：
> - 我们的产品包含 **`MAX`**、**`DEV`**、**`EDU`** 三种型号（SKU），其中**仅 `DEV` 与 `EDU` 两种型号的用户可以登录设备并使用 `/opt/vita/vpp_cli` 工具**执行下方的上传、安装、启动与调试命令。
> - **`MAX` 及其他非 `DEV`/`EDU` 型号的用户**不支持登录设备，也无法直接使用 `vpp_cli`，**只能通过 Vbot 手机 App 安装和管理 VPP 应用**。

在开发机将校验通过的 `.vbot` 传输至 `DEV` / `EDU` 设备（将 `ROBOT_HOST` 替换为实际设备地址，使用已分配的开发账号登录）：

```bash
export ROBOT_HOST="替换为你的设备地址"
ssh vbot@"$ROBOT_HOST" 'mkdir -p /userdata/vbot/vpp-packages'
scp dist/my-assistant-1.0.0.vbot vbot@"$ROBOT_HOST":/userdata/vbot/vpp-packages/
ssh vbot@"$ROBOT_HOST"
```

在设备终端执行安装、启动与验证：

```bash
# 1. 核对文件完整性并校验、安装
sha256sum /userdata/vbot/vpp-packages/my-assistant-1.0.0.vbot
/opt/vita/vpp_cli validate /userdata/vbot/vpp-packages/my-assistant-1.0.0.vbot
/opt/vita/vpp_cli install /userdata/vbot/vpp-packages/my-assistant-1.0.0.vbot

# 2. 启动应用并确认运行就绪（安装不会自动启动，需显式 run）
/opt/vita/vpp_cli run my-assistant
/opt/vita/vpp_cli status my-assistant       # 确认 actual_state / process / ready / network
/opt/vita/vpp_cli logs my-assistant         # 查看应用 stdout/stderr 日志

# 3. 调试验证
# 3a. Device + Agent 应用：直接调用 MCP 工具（先看顶层 ok，再看 result.isError）
/opt/vita/vpp_cli call my-assistant app_info --arguments '{}'
/opt/vita/vpp_cli call my-assistant light_start --arguments '{"red":49,"green":160,"blue":255,"duration_ms":3000}'
/opt/vita/vpp_cli call my-assistant light_stop --arguments '{}'

# 3b. 含公开 LAN HTTP 的应用：在同局域网浏览器访问（服务名统一建议为 web）
#     http://<设备局域网地址>:9080/apps/<app_id>/web/

# 4. 停止与卸载（卸载会移除本次安装实例；重装后不会恢复旧版私有 /data 数据）
/opt/vita/vpp_cli stop my-assistant
/opt/vita/vpp_cli uninstall my-assistant
/opt/vita/vpp_cli history my-assistant
```

### 5.5 运行意图恢复、版本更新限制与故障定位

- **运行意图持久化**：
  - 安装完成不会自动启动应用，须执行 `vpp_cli run <app_id>`。
  - 平台会持久化最后一次成功的 `run` 意图；显式执行 `vpp_cli stop <app_id>` 撤销意图。
  - 设备重启后，平台自动按持久化意图拉起应用并分配新的 `run_id`（不自动恢复旧播放进度或内存会话）。应用自身异常退出时不会自动无限重拉。
- **版本更新与数据生命周期限制（不支持无损升级）**：
  - **当前 VPP 1.0.0 版本不支持无损/就地升级（in-place upgrade）**：升级无法保留应用私有 `/data` 目录中的数据，且**卸载后重新安装也无法将旧版本数据恢复到新安装实例中**（每次 `install` 均分配全新的空私有 `/data` 目录）。
  - **更新步骤**：修改代码后递增 `manifest.json` 中的 `version`（例如 `1.0.0` -> `1.0.1`），重新执行 `pack-app` 与 `validate`；在设备上先 `stop` 并 `uninstall` 旧版本，再 `install` 与 `run` 新包。
  - **业务数据保留建议**：若应用存在需要跨版本留存的用户配置或数据，请在应用内提供导入/导出接口（如通过 LAN Web 的 `/api/export` 与 `/api/import`），并提醒用户在卸载重装前自行备份。

#### 常见故障定位速查

| 现象 / 错误 | 排查与处理 |
| --- | --- |
| `CONFIG_MISSING` / `CONFIG_INVALID` | 不要在设备普通 shell 直接运行 `python main.py`；须通过 `/opt/vita/vpp_cli run` 启动，开发机通过 `vpp_dev.py sim` 或 `vpp_dev.py test` 验证。 |
| `APP_NOT_READY` / `SERVICE_NOT_READY` | 纯 Device 或含公开 HTTP 的应用须先绑定监听端口，再在 15 s 内调用 `await runtime.ready()`，且 `GET /` 须返回 `< 500`。 |
| `GATEWAY_BIND_FAILED` | 公开 HTTP 服务端口绑定失败，查看 `vpp_cli logs` 与 `vpp_cli status`。 |
| 网页返回 `409 STALE_INSTANCE` / `503` / `404` | `409` 为应用重启后旧页面 `instance_id` 失效，刷新页面即可；`503` 为路由未就绪或应用已停止；`404` 为应用已卸载。 |
| `CAPABILITY_UNAVAILABLE` | 联网检查 `runtime.capabilities["network"]` 与 `status` 中的 `network` 字段；显示检查 `capabilities()["display_available"]`；循环动作检查目标预设是否支持循环。 |
| `RATE_LIMITED` / `RESOURCE_EXHAUSTED` | 检查双目 JPEG 1 Hz 限频、确认视觉类应用已将 `limits.resource_profile` 设为 `perception-small-v1`，并及时关闭不再使用的流会话。 |
| `CLEANUP_PENDING` | 平台后台正在确认任务或媒体清理；通过 `vpp_cli pending`、`vpp_cli operation` 查看进度，必要时运行 `vpp_cli recover`，不要手工修改平台系统目录。 |

---

## 6. 附录：能力边界说明

本节声明 VPP Python SDK（`vbot_app_sdk 1.0.0` / VPP 1.0.0）各项已提供能力的运行范围、规格上限、仲裁机制与资源边界，供应用架构设计与容量评估参考：

1. **运动与交互仲裁边界**：动作（`actions.play`）、表情（`expression.show`）、耳灯（`ear_light.set`）与基础姿态/头部控制（`motion.stand` / `lie_down` / `head`）均经平台安全准入与优先级仲裁执行，单次操作持续预算上限为 600,000 ms，实际执行效果受设备当前姿态、充电状态、安全策略及系统高层内容约束。遥控输入（`robot.teleop.v1`）仅接收归一化摇杆量（`hypot(vx, vy) <= 1.0`、`|wz| <= 1.0`，死区 `0.12`，默认帧率上限 50 Hz / `burst=2`），要求设备已处于站立就绪态，与身体动作互斥，手机/手柄人工接管时立即终止会话且不自动恢复；接收端 200 ms 无帧归零、1 s 无帧断连、30 s 零值空闲释放，不保证物理停稳的硬实时上界。
2. **音视频与屏幕媒体边界**：
   - **音频**：TTS 单次文本长度 1–80 字符；原始 PCM 会话固定为 16 kHz / 单声道 / s16LE（每帧 640 字节、20 ms）；音频文件播放支持 MP3 / FLAC / WAV，单曲最长 600 s，全机同一时刻仅输出一路 VPP 媒体，文件音量仅作用于当前 run。
   - **屏幕**：支持 JPEG / PNG / GIF（内存上传单张 ≤ 8 MiB、单 run 快照总量 ≤ 32 MiB；文件来源 ≤ 32 MiB、解码像素 ≤ 24 MP；GIF 画布 ≤ 4096×4096、单轮 ≤ 1,000 帧且 ≤ 60 s）；轮播列表上限 1,000 项，转场时长 200–1,000 ms；观看方向为 854×480 横屏，内部面板帧为 480×854。
   - **视频**：支持 MP4 / MOV / M4V 容器内的 8-bit 4:2:0 H.264 / H.265 Main，编码分辨率上限 1920×1080、输入 ≤ 30 fps、最长 600 s、屏幕输出 ≤ 25 fps；同一 run 内展示图片前须先停止当前视频。
3. **存储、包体与数据采集边界**：
   - **应用安装包体**：`.vbot` 压缩包上限 **512 MiB**，解压后载荷上限 **1 GiB**、最多 **10,000 个文件**、单文件路径 ≤ **256 字符**、元数据文件（`manifest.json` / 索引 / 信封）≤ **1 MiB**。
   - U 盘通道提供对目录与常规文件的只读访问（自动排除符号链接与设备节点）；应用持久化写入限于 64 MiB 私有 `/data` 目录，临时目录 `/tmp` 为 32 MiB。**注意：当前 VPP 1.0.0 版本不支持无损升级，升级无法保留私有 `/data` 数据，卸载后重装也无法恢复旧版 `/data` 数据（每次安装均为全新空目录）。**
   - 设备状态、事件、查询与媒体流均为只读通道，受各能力声明的速率、突发与 `max_hz` 上限约束（超限均直接报 `BAD_REQUEST`，不静默截断）；双目 JPEG 抓拍共用每 run 1 Hz 限频（单帧 ≤ 4 MiB）；BEV 栅格（`base_link` `128x128` uint8，上限 10 Hz，`0` 不代表可通行地面）与校正深度图（`stereo_right` 小端序 `16UC1` 毫米编码，上限 10 Hz，`0` 为无效值，`camera_calibration` 缺失时为 `None`）支持 `max_hz` 降频；遥控器 ADPCM 录音单轮上限 30 s。
4. **网络与服务入口边界**：
   - 每个应用最多声明 1 个公开 LAN HTTP 服务（经设备 9080 端口网关转发）与 1 个内部 MCP 服务（最多 64 个工具、16 并发会话、单请求体 ≤ 64 KiB）。
   - `network.internet.v1` 出站范围限定为 IPv4 TCP/UDP 通信，隔离设备本机内部地址、其他沙箱及链路本地地址。
5. **资源池与时序边界**：
   - 所有运行中的 Device 共享 3 GiB 内存硬上限（无 swap，默认并发上限 8 个 Device，单进程任务数上限 64）；隔离媒体处理服务单实例受独立内存与任务配额约束。
   - 动作、音频、屏幕与视频共享业务任务生命周期但不提供硬件级逐采样同步；不同数据源的时间戳来自各自时钟源，不可跨时钟直接相减，Python 沙箱用于应用编排而非硬实时闭环控制。
   - 硬件编解码（`codec.vpu.v1`）通过 `components.device.executables`（最多 16 个位于 `device/` 下的 AArch64 ELF 程序）直接调用 S100 硬件 VPU/ION 驱动资源，该类驱动缓冲属于共享硬件资源，须由应用确保及时归还与释放。
6. **时区和低功耗边界**
   - 可用的命名时区取决于设备的时区库，模拟器使用开发机时区。依赖设备本地时间的旧包应在升级后复核跨日行为。
   - 状态快照和订阅均不会唤醒设备。请求退出低功耗后，先等待订阅状态变为 `False`，再等待传感器返回新的有效数据。切换请求不会修改自动省电策略。
