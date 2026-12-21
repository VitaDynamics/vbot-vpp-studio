# VPP 本地仿真器（`simulator/mock_runtime`）

<p align="center"><a href="README.md">English</a> | 中文</p>

无需真机即可在开发机上运行并测试**未经任何修改**的 VPP 1.0.0 应用。

[Windows 版](../docs/windows.zh-CN.md) 的八条通道采用带会话校验的本机 TCP，图片以限长二进制数据传输。Unix 平台默认使用 Unix Socket 和文件描述符传递，也可以设置 `VPP_SIM_TRANSPORT=tcp` 测试 TCP。仿真器通过独立子进程入口加载应用，真机通信不变。

## 核心能力（一期与二期已完整实现）

1. **真实协议栈仿真（`MockVppHost`）**：
   - 完整实现控制通道（`runtime.ready` / `service_state` / `capabilities` / `actions` / `expression` / `ear_light` / `motion` / `teleop` / `tts.speak` / `watch_input` / `cancel_task`）。
   - 完整实现归一化摇杆遥控输入（`robot.teleop.v1`：站立姿态准入、0.12 死区、限频、身体动作互斥、200 ms 自动归零 / 1 s 断连 / 30 s 空闲释放看门狗、2D 运动学闭环反馈至里程计与 BEV 栅格，以及 `host.device.preempt_teleop()` 人工接管仿真）。
   - 完整实现二进制 PCM 推流与音频焦点仲裁（`AudioFocusState` / `watch_focus`）。
   - 完整实现虚拟只读 U 盘（挂载任意本地目录）、平台音频文件播放（`FilePlayback` + 音量 + 无缝接歌）。
   - 完整实现屏幕静图/GIF/轮播/转场（含 `SCM_RIGHTS` 文件描述符字节上传）与本地视频播放（`VideoPlayback`）。
   - 完整实现设备数据与二进制媒体流（7 类状态读取、4 类事件流、电机固件/相机标定查询、双目 JPEG 抓拍含 1 Hz 限频、H.265 流、BEV 占用高度栅格 `perception.bev_map.v1`、校正 `16UC1` 深度图 `perception.depth.v1` 含可空标定降级、麦克风 PCM、遥控器 ADPCM），对齐真机的 `max_hz` 超限 `BAD_REQUEST` 校验、`DataPace` 分数周期采样、周期推帧（`--stream-hz`）、会话配额上限与 `NO_DATA`/`STALE_DATA` 断流故障注入。
   - **默认开启严格 Capability 门禁**：未在 `manifest.json` 声明的能力会直接抛出 `CAPABILITY_NOT_DECLARED`，提前拦截配置疏漏。
2. **零改造运行真实 App 与模拟 `:9080` 反向代理网关（`SimAppProcess` / `SimHttpGateway`）**：
   - 自动注入仿真运行时环境，应用代码仍正常调用 `Runtime.from_env()`。
   - 自动为 LAN HTTP 应用拉起本地反向代理网关（`sim.gateway_url()`），真实执行 `/apps/<app_id>/<service>/` 前缀剥离、`GET /` 探活（`< 500`）与 SSE 透传；未就绪返回 `503`，前端误写绝对根路径 `/api/...` 直接返回 `404`。
   - 自动检测内部 MCP 服务就绪，支持 CLI 一次调用 MCP 工具并输出结构化结果。
   - 使用 `SimAppProcess` 启动应用时，`runtime.service_state(name).state` 在网关探活通过前为 `preparing`，通过后为 `ready`，撤销后为 `revoked`。启动探活失败报 `SERVICE_NOT_READY`。单独使用没有网关的 `MockVppHost` 时，以 `runtime.ready()` 调用作为就绪信号。
3. **离线浏览器可视化调试面板（`simulator/web_preview/`、`--ui`）**：
   - 纯 Python 标准库实现，浏览器实时渲染 854×480 虚拟屏幕、RGB 耳灯动效、动作/表情/头部/TTS 字幕、基于 128×128 BEV 栅格的 3D 障碍物地图、2D 里程计/遥控轨迹，内置事件与故障一键注入面板及 SSE 审计时间轴。
4. **可回放场景剧本与结构化验收报告（`simulator/scenarios/`、`--scenario`、`--report`）**：
   - 支持按时间轴确定性回放低电量、障碍物逼近、深度标定缺失降级、遥控接管等剧本，并在退出时输出结构化 JSON 审计报告供 CI 与 Coding Agent 自动断言。

## 无界面仿真

Windows、Linux 和 macOS 在仓库根目录运行 `python vpp.py doctor`。自动化验收用 `python vpp.py verify apps/my-app --report dist/audit.json`。只仿真时运行 `python vpp.py sim apps/my-app --duration 2`。临时目录过长时默认自动改用本机 TCP。详见[环境准备](../skills/vpp-workspace-setup/SKILL.md)。

## 场景断言与报告

仿真进程和应用测试分别使用临时工程副本。相对路径产生的文件随副本清理。应用仍以当前用户权限运行，只运行可信代码。

假设应用需要在低电量时提醒一次，可将以下场景保存为 `low.json`。断言按顺序检查截至该时刻的累计请求数和最近一次语音内容。这只能证明仿真器收到请求。真实声音需要设备验收。

```json
{
  "steps": [
    {"at_ms": 0, "action": "battery", "params": {"soc_percent": 15}},
    {"at_ms": 1500, "action": "assert", "params": {"counts": {"speeches": 1}, "last_speech_contains": "电量"}},
    {"at_ms": 3000, "action": "assert", "params": {"counts": {"speeches": 1}}}
  ]
}
```

运行 `python vpp.py verify apps/my-app --scenario low.json --report dist/audit.json`。支持 `ready_called`、`counts` 中的非负整数和 `last_speech_contains`。一条断言失败就终止打包。按应用预期设置观察时间。

默认导出摘要，包含应用 ID、版本、就绪状态、计数和通过的断言数量。仅在需要原始语音、操作参数和事件时加 `--detailed-report`。本地控制台中的工具返回值和测试日志也可能包含隐私信息。报告应保存在工程外，可复用同一份 Studio 报告路径，不会覆盖场景或其他 JSON。

## 目录构成

- `simulator/mock_runtime/host.py`：协议级宿主机仿真 `MockVppHost`（覆盖控制、PCM、屏幕 FD 上传、数据与媒体流、`DataPace`、Teleop 看门狗、配额与 Capability 门禁）。
- `simulator/mock_runtime/state.py`：虚拟机器人状态机 `VirtualDeviceState`、`DataPace`、`AuditLog`、2D 遥控运动学闭环与动态 BEV/深度合成。
- `simulator/mock_runtime/gateway.py`：模拟 `:9080` 反向代理网关 `SimHttpGateway`（`/apps/<app_id>/<service>/` 前缀剥离、`GET /` 探活与 SSE 透传）。
- `simulator/mock_runtime/scenario.py` 与 `simulator/scenarios/`：声明式时间轴场景回放引擎与内置多传感器剧本。
- `simulator/mock_runtime/runner.py` / `__main__.py`：零改造拉起真实 VPP 应用子进程的 `SimAppProcess` 与 CLI 入口（支持 `--ui`、`--scenario`、`--report`、`--stream-hz`、`--gateway-port`）。
- `simulator/web_preview/`：零外部依赖浏览器可视化调试台（`WebPreviewServer` + `index.html`）。
- `simulator/fixtures/`：标准仿真测试素材（`sample_16k_mono.wav`、`sample_tone_16k.wav`、`sample_image.jpg`、`sample_anim.gif`、`sample_anim_multiframe.gif`、`sample_h265_annexb.h265`），可直接作为 `--usb-dir` 挂载测试。

## 快速用法

```bash
# 拉起应用 + 离线浏览器可视化调试台，并挂载测试素材作为虚拟 U 盘
python vpp.py sim apps/my-app --usb-dir ./simulator/fixtures --ui

# 确定性回放场景剧本并输出结构化 JSON 审计报告
python vpp.py sim apps/my-app \
  --scenario simulator/scenarios/low_battery_and_interrupt.json \
  --stream-hz 5 --report /tmp/sim-report.json

# 启动 MCP 应用并直接调用一个工具验证返回值
python vpp.py sim apps/my-assistant --call light_start --arguments '{"red":40,"green":160,"blue":255,"duration_ms":3000}'
```
