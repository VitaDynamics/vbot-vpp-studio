# Windows x64 快速开始

[English](windows.md) | 中文

**[下载 Windows x64 离线版 (v1.1.1 · ZIP)](https://github.com/VitaDynamics/vbot-vpp-studio/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip)** · [国内镜像下载](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip) · [版本说明与校验文件](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.1.1)

## 使用完整离线包

工作区和仿真调试台首次启动时默认显示英文。在任一页面顶部打开 **English** 下拉菜单，选择「简体中文」。浏览器允许 Cookie 时，两个页面会共用并记住这项设置。切换语言不会重启仿真或改动应用数据。

1. 将 `vbot-vpp-studio-windows-x64.zip` 完整解压到可写的本地文件夹。保留 `runtime` 和其他子目录。无需管理员权限、WSL、Docker、Git 或系统 Python。仓库的源码 ZIP 不含运行环境。
2. 打开解压后的 `vbot-vpp-studio` 文件夹，双击 **VPP Studio.exe**。保持控制台开启。如果浏览器未自动打开，复制控制台中的本机地址。点击「环境诊断」，检查依赖、仿真通信、图片上传、打包和校验。
3. 输入应用 ID `photo-album`。勾选 Agent 编写对话技能，勾选 Device 运行设备程序，也可同时选择两者。右侧会预览生成的文件。点击「创建工程」。使用编辑器或 Coding Agent 打开整个 Studio 目录，应用代码在 `apps/photo-album`。已有工程可复制到 `apps/<app_id>` 后刷新。
4. 含 Device 的工程可点击「启动仿真」进入「调试台」。若创建时勾选「附带局域网状态页」，还可从「应用预览」查看状态接口，调整模拟电量后刷新验证。仅含 Agent 时直接进入下一步。修改代码后点击「重启仿真」。仿真与应用测试会在当前用户权限下执行代码，只运行可信工程。
5. 点击「打包校验」，在 `dist` 找到 `.vbot`。通过 Vbot 手机 App 安装。DEV 和 EDU 用户也可使用设备 CLI，详见[兼容矩阵](compatibility.zh-CN.md)。
6. 点击「停止仿真」。在控制台按 Ctrl+C 退出 Studio。升级时解压到新目录，再复制自己的工程与产物。

多个工程可按名称或 ID 搜索。操作记录显示本次会话中的最近操作，可逐条查看详细输出。[仿真调试台](../simulator/web_preview/README.zh-CN.md) 支持筛选事件和导出报告。

## 工程详情

点击工程名展开详情。启动仿真或打包后，工作区会自动展开当前工程。

- **仿真日志** 显示最近 120 行启动信息、标准输出和错误输出。可暂停滚动并复制。日志只留在当前 Studio 会话中。
- **重启仿真** 先检查代码。检查失败时原仿真继续运行。检查通过后会重新初始化模拟设备和临时数据，已打开的调试台自动切换到新进程。局域网状态页需从「应用预览」重新打开。
- **运行测试** 仅在工程含 `tests/` 时显示。可以单独运行单元测试，查看和复制结果，无需打包。
- **定位安装包** 在 Windows 文件资源管理器中选中本次会话上次打包的 `.vbot`。也可复制路径或构建时的 SHA-256 摘要。

调试台按 **854×480 横屏** 显示应用画面。点击「试放图片」或将图片拖到屏幕上，在本机对比「完整显示」和「居中裁剪」。试放不上传图片或修改工程。点击「返回仿真」恢复实时画面。

## PowerShell 和 Coding Agent

在解压目录中运行。下列命令以新工程为例。如已在网页创建工程，跳过创建命令。

```powershell
.\vpp.exe doctor
.\vpp.exe lookup screen http
.\vpp.exe new-app photo-album --components agent device --agent-tool --lan-page
.\vpp.exe verify apps/photo-album --call app_info
.\vpp.exe dev apps/photo-album
# 在控制台按 Ctrl+C 停止，或另开一个终端执行打包
.\vpp.exe build apps/photo-album
.\vpp.exe validate dist/photo-album-1.0.0.vbot
```

`dev` 进行静态检查并打开调试台。使用 `--no-browser` 禁止自动打开浏览器。无人值守验证用 `sim apps/photo-album --duration 2 --report report.json`。单选组件时用 `--components agent` 或 `--components device`。两者同时选择时可加 `--agent-tool`，允许 Agent 调用设备提供的只读工具，用 `sim apps/photo-album --call app_info` 验证。含 Device 时可加 `--lan-page` 提供局域网状态页。仅 Agent 工程直接执行 `build`。原有 `--template` 命令仍可使用。

`build` 依次检查工程、运行已有的 `tests/`、打包并校验，输出文件路径、SHA-256 和测试状态。工程没有测试目录时会明确标注。要强制要求测试目录，另运行 `test-app`。已有同名产物在新包完成暂存校验后替换。

## 开发边界与排查

- 离线包内置 Python 3.13、Windows 依赖、FLAC 和 Zstd。设备仍使用 Python 3.10。静态检查按 3.10 语法解析，提示可能缺失的模块，无法覆盖所有标准库差异与动态导入。使用 `runtime.resources`、`runtime.data` 和 `runtime.temp` 访问文件。应用包不包含 PC 解释器。
- 本机通信仅监听 `127.0.0.1` 的动态端口。每轮仿真使用独立凭证。模拟硬件读数与媒体数据只用于开发。S100 VPU 模板打包前需提供[真实 AArch64 辅助程序](../templates/vpu-codec-app/dev/README.zh-CN.md)，硬件效果需在设备验证。
- 路径过长或 OneDrive 文件占用时，将工作区移至较短的本地路径如 `C:\VPP`，确保资源已下载，再重试。不要将符号链接、目录联接或仅大小写不同的同名文件放进应用。

## 源码工作区

把仓库链接和需求交给 Agent 时，从 [AGENTS.md](../AGENTS.md) 开始。Windows x64 支持 CPython 3.10–3.14。也可用 `uv run --no-project --python 3.13 vpp.py doctor`。依赖自动准备到 `.vpp/`。只在选用 FLAC 或 Zstd 压缩时才需要额外的原生库。目录软链接不可用时直接读 `skills/`。

```powershell
py -3 vpp.py doctor
py -3 vpp.py verify templates/device-web-app
```
