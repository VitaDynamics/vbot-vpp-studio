# Official VPP 1.0.0 Showcase Examples

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

Complete, runnable, packable **VPP 1.0.0** reference applications you can simulate locally, inspect, customize with a Coding Agent, and deploy directly to a VBOT robot.

| Example | Profile | Highlights | Step-by-Step Tutorial |
| --- | --- | --- | --- |
| [Battery dashboard](battery-board/) | Device LAN page | Poll the gateway for battery readings. Includes HTTP and optional browser tests. | `python vpp.py verify examples/battery-board` |
| [`skydive-cockpit`](skydive-cockpit/) | `python310-s100-v1` (Device Web) | Computer-Use-Agent-friendly LAN cockpit for **OpenAI Skydive**: 30 fps H.265 fMP4 live video (pure-Python remuxer + browser MSE hardware decode) + 2D detections overlay, BEV & depth `< 0.45m` auto-brake guard, discrete step Teleop (`1.0m` forward / `90°` turns via `move_for`), emergency stop, safe preset actions, TTS voice, and one-click Skydive prompt copy. | [10-Minute Skydive Tutorial](../docs/tutorials/skydive-teleop-cockpit.md) |

## Quick Run & Pack

```bash
python3 tools/cli/vpp_dev.py check examples/skydive-cockpit
python3 tools/cli/vpp_dev.py test-app examples/skydive-cockpit
python3 tools/cli/vpp_dev.py sim examples/skydive-cockpit --ui
python3 tools/cli/vpp_dev.py pack-app examples/skydive-cockpit --output dist/skydive-cockpit-1.0.0.vbot
python3 tools/cli/vpp_dev.py validate dist/skydive-cockpit-1.0.0.vbot
```
