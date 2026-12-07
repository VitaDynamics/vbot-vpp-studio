# VPP 本地仿真器（`simulator/mock_runtime`）

<p align="center"><a href="README.md">English</a> | 中文</p>

无需真机即可在开发机上运行并测试**未经任何修改**的 VPP 1.0.0 应用。

## 核心能力（一期已完整实现）

1. **真实协议栈仿真（`MockVppHost`）**：
   - 完整实现控制通道（`runtime.ready` / `service_state` / `capabilities` / `actions` / `expression` / `ear_light` / `motion` / `teleop` / `tts.speak` / `watch_input` / `cancel_task`）。
   - 完整实现归一化摇杆遥控输入（`robot.teleop.v1`：站立姿态准入、0.12 死区、限频、身体动作互斥及 `host.device.preempt_teleop()` 人工接管仿真）。
   - 完整实现二进制 PCM 推流与音频焦点仲裁（`AudioFocusState` / `watch_focus`）。
   - 完整实现虚拟只读 U 盘（挂载任意本地目录）、平台音频文件播放（`FilePlayback` + 音量 + 无缝接歌）。
   - 完整实现屏幕静图/GIF/轮播/转场（含 `SCM_RIGHTS` 文件描述符字节上传）与本地视频播放（`VideoPlayback`）。
   - 完整实现设备数据与二进制媒体流（7 类状态读取、4 类事件流、电机固件/相机标定查询、双目 JPEG 抓拍含 1 Hz 限频、H.265 流、BEV 占用高度栅格 `perception.bev_map.v1`、校正 `16UC1` 深度图 `perception.depth.v1` 含可空标定降级、麦克风 PCM、遥控器 ADPCM）及与真机一致的各能力 `max_hz` 超限 `BAD_REQUEST` 校验。
   - **默认开启严格 Capability 门禁**：未在 `manifest.json` 声明的能力会直接抛出 `CAPABILITY_NOT_DECLARED`，提前拦截配置疏漏。
2. **零改造运行真实 App（`SimAppProcess` / `vpp_dev.py sim`）**：
   - 自动注入仿真运行时环境，应用代码仍正常调用 `Runtime.from_env()`。
   - 自动检测 LAN HTTP 端口与内部 MCP 服务就绪，支持 CLI 一次调用 MCP 工具并输出结构化结果。
3. **脚本化故障与事件注入（`host.device`）**：
   - 电量/里程计/运动/定位/UWB/检测状态更新；
   - 触摸/遥控按键/语音唤醒/ASR/人体姿态事件注入；
   - U 盘热插拔、输入打断、音频焦点抢占、屏幕遮挡仿真。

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

- `simulator/mock_runtime/host.py`：协议级宿主机仿真 `MockVppHost`（覆盖全部控制、PCM、屏幕 FD 上传、数据与媒体流通道及 Capability 门禁）。
- `simulator/mock_runtime/state.py`：虚拟机器人状态机 `VirtualDeviceState`（传感器状态、任务生命周期、事件与故障注入）。
- `simulator/mock_runtime/runner.py` / `__main__.py`：零改造拉起真实 VPP 应用子进程的 `SimAppProcess` 与 CLI 入口。
- `simulator/fixtures/`：标准仿真测试素材（`sample_16k_mono.wav`、`sample_image.jpg`、`sample_anim.gif`），可直接作为 `--usb-dir` 挂载测试。

## 快速用法

```bash
# 使用仓库自带测试素材作为虚拟 U 盘运行 LAN Web 或 MCP 应用（按 Ctrl+C 停止）
python tools/cli/vpp_dev.py sim apps/my-app --usb-dir ./simulator/fixtures

# 启动 MCP 应用并直接调用一个工具验证返回值
python tools/cli/vpp_dev.py sim apps/my-assistant --call light_start --arguments '{"red":40,"green":160,"blue":255,"duration_ms":3000}'
```

## 后续演进路线（二期规划）
- `simulator/web_preview/`：浏览器可视化调试面板（实时渲染 480×854 屏幕画面、耳灯 RGB 动效、TTS 字幕、虚拟按键/滑块注入与事件时间轴）。
- `simulator/fixtures/` 扩展：补充可回放多传感器轨迹与 H.265 测试码流数据集。
