# 更新日志

[English](CHANGELOG.md) | 中文

## 未发布

- `verify` 自动核对 MCP 工具契约，提供可独立保存的交付摘要。自动化错误统一返回 JSON。三平台 CI 验证电量看板在浏览器中自动更新。
- 新增面向 Coding Agent 的跨平台源码入口 `python vpp.py`。Windows、Linux、macOS 首次运行 `doctor` 准备依赖，`verify` 一次执行检查、限时仿真、测试、打包和校验。
- 新增 Windows x64 离线包、浏览器工作区、`dev` 和 `build` 命令、本机 TCP 仿真与跨平台打包。详见 [Windows 使用指南](docs/windows.zh-CN.md)。
- 对齐设备 HTTP 服务状态。工作区支持组合 Agent 与 Device、搜索工程和查看操作记录。调试台新增大头四足模型、3D 障碍物地图和事件筛选。
- 设备屏幕改为 854×480 横屏，支持试放图片和切换轮播预览。工作区可查看日志、重启仿真、单独运行测试和定位安装包。
- 在支持该功能的平台上，Device 应用默认使用设备本地时间。升级时请检查按日统计，移除重复添加的时差。
- 新增 `system.power_state.v1`，通过 `robot.data.get` 读取快照，通过 `robot.system.watch_power_saving()` 订阅低功耗状态。`robot.system.set_power_saving(enabled)` 单独声明控制权限，配套更新模拟器和[示例](recipes/11-timezone-and-power/README.zh-CN.md)。

## 1.0.0 (2026-12-07)

- **VBOT VPP Studio** 首次公开发布，适配 **VPP 1.0.0**（`vbot_app_sdk 1.0.0`，`runtime_profile: "python310-s100-v1"` / `"agent-content-v1"`，支持的机器人系统软件版本详见[版本兼容矩阵](docs/compatibility.zh-CN.md)）。
- 仓库内置完整 `vbot_app_sdk` Python 源码与零依赖 `.vbot` 打包/校验器；并在 Release `v1.0.0`（同步镜像至腾讯 CNB）中发布 `vbot_app_sdk-1.0.0-py3-none-any.whl` 与全部 30 个 Linux x86_64 / Python 3.10 离线依赖 wheel。
- 新增机器可读事实源 `catalog/`（`capabilities.json` 含全量 `max_hz` 上限与 `recipe`/`guide_section` 直达路由、`actions.json` 含 27 项默认动作/表情预设名称、`sdk-api-index.json`、`error-codes.json`、`runtime-packages.json`）与严格 JSON `schemas/`。
- 新增协议级本地仿真引擎 `simulator/mock_runtime/`（`MockVppHost`、`VirtualDeviceState`、`SimAppProcess`）与 `simulator/fixtures/` 标准测试素材，完整支持控制、归一化摇杆遥控输入（`robot.teleop.v1`）、TTS、PCM、只读 U 盘、音频文件播放、屏幕静图/GIF/轮播、视频、设备状态/事件/查询/媒体流（含只读 BEV 占用栅格 `perception.bev_map.v1` 与校正深度图 `perception.depth.v1`）、`max_hz` 超限 `BAD_REQUEST` 校验与严格 Capability 门禁。
- 新增面向 Agent 高 Token 利用率的 `vpp_dev.py lookup` 单命令精准查询工具、静态 AST `max_hz` 与能力漏配检查（`vpp_dev.py check`）、6 个 Coding Agent 工作流 Skills、4 套官方工程模板（含地瓜 S100 硬件 VPU 编解码）、10 个能力配方、双语 `CONTRIBUTING` 能力文档维护规范与完整 VPP 1.0.0 开发者指南。
