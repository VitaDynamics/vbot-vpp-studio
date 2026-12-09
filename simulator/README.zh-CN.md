# VPP 本地仿真器（`simulator/mock_runtime`）

<p align="center"><a href="README.md">English</a> | 中文</p>

无需真机即可在开发机上运行并测试**未经任何修改**的 VPP 1.0.0 应用。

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
3. **离线浏览器可视化调试面板（`simulator/web_preview/`、`--ui`）**：
   - 纯 Python 标准库实现，浏览器实时渲染 480×854 虚拟屏幕、RGB 耳灯动效、动作/表情/头部/TTS 字幕、128×128 BEV 栅格热力图、2D 里程计/遥控轨迹，内置事件与故障一键注入面板及 SSE 审计时间轴。
4. **可回放场景剧本与结构化验收报告（`simulator/scenarios/`、`--scenario`、`--report`）**：
   - 支持按时间轴确定性回放低电量、障碍物逼近、深度标定缺失降级、遥控接管等剧本，并在退出时输出结构化 JSON 审计报告供 CI 与 Coding Agent 自动断言。

## 环境准备（从 Release `v1.0.0` 离线安装）

在开发机运行 MCP / LAN Web 应用仿真前，推荐从 [腾讯 CNB 国内镜像](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0) 或 [GitHub Release `v1.0.0`](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0) 下载离线依赖包与 SDK wheel（Linux x86_64 / Python 3.10，详见 [`sdk/README.zh-CN.md`](../sdk/README.zh-CN.md)）：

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
python3 tools/cli/vpp_dev.py sim apps/my-app --usb-dir ./simulator/fixtures --ui

# 确定性回放场景剧本并输出结构化 JSON 审计报告
python3 tools/cli/vpp_dev.py sim apps/my-app \
  --scenario simulator/scenarios/low_battery_and_interrupt.json \
  --stream-hz 5 --report /tmp/sim-report.json

# 启动 MCP 应用并直接调用一个工具验证返回值
python3 tools/cli/vpp_dev.py sim apps/my-assistant --call light_start --arguments '{"red":40,"green":160,"blue":255,"duration_ms":3000}'
```
