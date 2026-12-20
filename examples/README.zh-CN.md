# VPP 1.0.0 官方实战示例（Examples）

<p align="center"><a href="README.md">English</a> | 中文</p>

本目录提供开箱即用、可直接本地仿真与一键打包 `.vbot` 的完整 **VPP 1.0.0** 实战应用，供开发者学习对照或交给 Coding Agent 二次创作。

| 示例工程 | 应用形态 | 核心亮点 | 配套实战教程 |
| --- | --- | --- | --- |
| [电量看板](battery-board/) | Device 局域网页面 | 通过网关读取电量并自动刷新，提供 HTTP 和可选浏览器测试。 | `python vpp.py verify examples/battery-board` |
| [`skydive-cockpit`](skydive-cockpit/) | `python310-s100-v1`（纯 Device LAN Web） | 面向 **OpenAI Skydive** 等桌面视觉 Agent 设计的具身网页驾驶舱：纯 Python 零依赖 30 fps H.265 fMP4 实时图传（浏览器 MSE 硬件解码）+ 2D 检测框叠加、BEV 避障雷达与深度 `< 0.45m` 自动防撞、离散步进遥控（前进 1.0m / 左右转 90°）、急停、安全动作表情、TTS 喊话与一键复制 Skydive 提示词。 | [10 分钟接入 OpenAI Skydive 实战教程](../docs/tutorials/skydive-teleop-cockpit.zh-CN.md) |

## 快速仿真、测试与打包

```bash
python3 tools/cli/vpp_dev.py check examples/skydive-cockpit
python3 tools/cli/vpp_dev.py test-app examples/skydive-cockpit
python3 tools/cli/vpp_dev.py sim examples/skydive-cockpit --ui
python3 tools/cli/vpp_dev.py pack-app examples/skydive-cockpit --output dist/skydive-cockpit-1.0.0.vbot
python3 tools/cli/vpp_dev.py validate dist/skydive-cockpit-1.0.0.vbot
```
