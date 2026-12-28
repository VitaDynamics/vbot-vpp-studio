# VPP 能力参考配方（Recipes）

<p align="center"><a href="README.md">English</a> | 中文</p>

按能力域拆分的可复用标准代码范例：

- [`01-actions-expression-earlight`](01-actions-expression-earlight/README.zh-CN.md) — 动作、表情、耳灯、基础运动与输入打断监听（[`recipe.py`](01-actions-expression-earlight/recipe.py)）
- [`02-tts-and-pcm-streaming`](02-tts-and-pcm-streaming/README.zh-CN.md) — TTS 语音播报、16 kHz PCM 推流与音频焦点仲裁（[`recipe.py`](02-tts-and-pcm-streaming/recipe.py)）
- [`03-usb-music-web-player`](03-usb-music-web-player/README.zh-CN.md) — 只读 U 盘文件浏览与平台音频文件播放（[`recipe.py`](03-usb-music-web-player/recipe.py)）
- [`04-screen-slideshow-and-video`](04-screen-slideshow-and-video/README.zh-CN.md) — 屏幕静图、GIF 动图、转场轮播与本地视频播放（[`recipe.py`](04-screen-slideshow-and-video/recipe.py)）
- [`05-sensors-and-events-monitor`](05-sensors-and-events-monitor/README.zh-CN.md) — 设备状态快照、传感器变化订阅与触摸/按键/语音/姿态事件（[`recipe.py`](05-sensors-and-events-monitor/recipe.py)）
- [`06-camera-and-audio-streams`](06-camera-and-audio-streams/README.zh-CN.md) — 相机 JPEG 抓拍、标定查询、H.265 视频流、麦克风 PCM 与遥控器 ADPCM（[`recipe.py`](06-camera-and-audio-streams/recipe.py)）
- [`07-internet-and-mcp-agent`](07-internet-and-mcp-agent/README.zh-CN.md) — IPv4 出站联网（含离线降级）与 MCP 工具编排（[`recipe.py`](07-internet-and-mcp-agent/recipe.py)）
- [`08-s100-vpu-h265-decode`](08-s100-vpu-h265-decode/README.zh-CN.md) — 地瓜 S100 硬件 VPU H.265 直解（`codec.vpu.v1`）（[`recipe.py`](08-s100-vpu-h265-decode/recipe.py)）
- [`09-teleop-joystick-control`](09-teleop-joystick-control/README.zh-CN.md) — 归一化摇杆遥控输入（`robot.teleop.v1`）（[`recipe.py`](09-teleop-joystick-control/recipe.py)）
- [`10-bev-map-and-depth-streams`](10-bev-map-and-depth-streams/README.zh-CN.md) — 只读 BEV 占用高度栅格与校正深度图流（`perception.bev_map.v1`、`perception.depth.v1`）（[`recipe.py`](10-bev-map-and-depth-streams/recipe.py)）
- [`11-timezone-and-power`](11-timezone-and-power/README.zh-CN.md) — 本地时间、低功耗订阅与传感器采样（[`recipe.py`](11-timezone-and-power/recipe.py)）
