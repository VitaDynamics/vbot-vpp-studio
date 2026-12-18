# 10 分钟实战：用 VBOT VPP 打造网页驾驶舱，让 OpenAI Skydive 实时“看见并开动”实体机器狗

<p align="center"><a href="skydive-teleop-cockpit.md">English</a> | 中文</p>

> **你将做出什么**：一个仅 **24 KB** 的局域网 VPP 网页驾驶舱（`examples/skydive-cockpit`）。**无需编写额外桥接脚本、无需在 Mac 上装任何客户端插件**，打开浏览器就能配合 OpenAI Skydive 通过 **30 fps 第一视角实时画面 + BEV 激光雷达** 直接遥控 VBOT 实体机器狗行走、转向、避障、做表情和语音互动。
>
> **适合谁 & 门槛**：会基本终端命令即可上手；**手头没有实体机器狗也能做完**（第 3 步支持用内置仿真器在电脑上直接让 Skydive 试开虚拟机器狗）。
>
> **适用版本**：VPP 1.0.0 / `vbot_app_sdk 1.0.0` / Python 3.10+ / macOS ChatGPT 桌面端（Skydive）。

---

## 开始前：1 分钟看懂整体流程与驾驶舱布局

### 1. 整体工作原理（为什么 30 秒就能跑通？）

```mermaid
flowchart LR
    A["1. 你对 Mac 开口下指令<br/>（支持随时打断改道）"] --> B["2. OpenAI Skydive<br/>实时看屏幕视频流 + 听语音"]
    B -->|"3. 点击大按钮 / 按 W A S D Q E / Space"| C["4. Mac 浏览器驾驶舱<br/>http://机器人IP:9080/apps/skydive-cockpit/web/"]
    C -->|"5. 下发步进/急停/动作/喊话"| D["6. VBOT 机载 VPP 应用<br/>examples/skydive-cockpit (24 KB)"]
    D -->|"30fps H.265 实时画面 + BEV 雷达 + 检测框"| C
    D -->|"Teleop 遥控 + <0.45m 自动防撞 + 动作/TTS"| E["7. 实体 VBOT 机器狗"]
```

### 2. 10 分钟实操路线图

```mermaid
flowchart LR
    S1["Step 1<br/>拉取 vbot-vpp-studio<br/>初始化工程（1 分钟）"] --> S2["Step 2<br/>任选：直接用成品<br/>或 AI 一句话生成（3 分钟）"]
    S2 --> S3["Step 3<br/>静态检查 + 零真机<br/>本地仿真试开（2 分钟）"]
    S3 --> S4["Step 4<br/>打包 .vbot 并安装<br/>到 VBOT 机器狗（2 分钟）"]
    S4 --> S5["Step 5<br/>打开浏览器驾驶舱<br/>唤起 Skydive 起飞（2 分钟）"]
```

### 3. 驾驶舱界面分区一览（为什么这样设计不会撞墙？）

普通给人类用的“虚拟摇杆拖拽网页”交给桌面视觉 Agent 很容易按过头或撞墙。`skydive-cockpit` 专门按 **AI 友好（Computer-Use Native）** 做了 4 个分区：

```mermaid
flowchart TB
    HUD["顶部状态回执栏（HUD）：姿态 STANDING | 遥控 READY | 上一条指令结果 DONE | 电量 | 一键复制 Skydive Prompt"]
    subgraph MAIN["左右分栏主控区"]
      direction LR
      subgraph LEFT["左侧：30 fps 实时视觉区"]
        L1["红绿灯测距条：FRONT CLEAR 1.59m（绿）/ OBSTACLE 0.38m（红）"]
        L2["30fps H.265 第一视角画面 + 左/中/右三分参考线 + 黄色 2D 目标检测框"]
      end
      subgraph RIGHT["右侧：雷达 + 离散操控 + 互动区"]
        R1["BEV 激光雷达俯视图 + Auto-Brake (<0.45m 自动刹停开关)"]
        R2["大红 STOP ALL (Space) + 3×3 步进按钮（前进 1.0m / 左右转 90° / 站立趴下）+ 头控"]
        R3["7 项安全预设动作表情按钮 + 80 字 TTS 喊话输入框"]
      end
    end
    HUD --> MAIN
```

- **单点即停，不怕按过头**：后端调用 `teleop_session.move_for()`，点一下 `FORWARD 1.0m (W)` 或 `TURN LEFT 90° (Q)` 就精准走完并自动停稳。
- **双层安全底线**：机载后端每 `220 ms` 检查 BEV + 深度，前方 `< 0.45m` 自动拦截前进；VPP 底层 Teleop 原生具备 `200 ms` 断帧归零、`1 s` 断连与手机/手柄随时优先级抢占；Mac 端双击 `Esc` 秒停 Skydive。

---

## Step-by-Step 实操指引

### Step 1：拉取开源工坊 `vbot-vpp-studio`（约 1 分钟）

打开终端执行：

```bash
# 国内用户推荐使用腾讯 CNB 镜像（速度更快）
git clone https://cnb.cool/Vbot/vbot-vpp-studio.git
# 或 GitHub 源：git clone https://github.com/VitaDynamics/vbot-vpp-studio.git

cd vbot-vpp-studio
```

> **仅做静态检查与打包 `.vbot`**：系统自带 Python 3.10+ 即可，无需额外装包。
> **如需运行本地仿真器（第 3 步）**：按 [`sdk/README.zh-CN.md`](../../sdk/README.zh-CN.md) 30 秒初始化离线 Python 3.10 `.venv` 环境。

**成功标志**：运行 `python3 tools/cli/vpp_dev.py doctor` 输出环境信息且无报错。

---

### Step 2：准备驾驶舱代码（两种方式任选，约 3 分钟）

#### 路径 A（最快上手）：直接使用已验证成品

仓库已内置完整参考工程 [`examples/skydive-cockpit/`](../../examples/skydive-cockpit/)，包含以下 4 个核心模块，可直接跳到 **Step 3** 运行和打包：

| 文件 | 作用 |
| --- | --- |
| [`manifest.json`](../../examples/skydive-cockpit/manifest.json) | 声明 `perception-small-v1`、`services.web`、必填能力（H.265 视频/Teleop/动作/TTS/姿态/电量）与可选感知能力（BEV/深度/2D 检测/里程计/JPEG 降级） |
| [`device/hevc_fmp4.py`](../../examples/skydive-cockpit/device/hevc_fmp4.py) & [`device/perception.py`](../../examples/skydive-cockpit/device/perception.py) | 零依赖纯 Python 将 `camera.left.video.h265.quarter.v1` 封装为单帧 fMP4（`~30 fps / ~65 KB/s`），支持明文 `http://` 下 macOS Chrome / Safari 硬件解码 |
| [`device/controller.py`](../../examples/skydive-cockpit/device/controller.py) | 离散步进遥控（前进 1.0m / 慢进 0.25m / 左右转 90° / 平移 / 后退）、`< 0.45m` 分片自动防撞、急停、头控、安全动作与 TTS 喊话 |
| [`resources/web/`](../../examples/skydive-cockpit/resources/web/) | 全相对路径 `./api/*` 与 `./assets/*` 前端，含 MSE 低延迟追帧播放、JPEG 自动降级与一键复制 Skydive 提示词 |

#### 路径 B（体验 AI 自动编程）：用 Coding Agent 一句话从零生成

如果你想亲自体验 VPP 的 **Agent-Native 开发流**，先初始化一个空白 Web 模板：

```bash
python3 tools/cli/vpp_dev.py new-app my-skydive-cockpit \
  --template device-web-app \
  --output apps/my-skydive-cockpit
```

然后用 **Claude Code / Cursor / Codex / Antigravity** 打开 `vbot-vpp-studio` 仓库，直接粘贴以下 Prompt（Agent 会自动按 `AGENTS.md` 调用 `vpp_dev.py lookup` 获取精确接口，不猜不编造）：

```text
请帮我在 apps/my-skydive-cockpit 中开发一个面向 OpenAI Skydive（实时桌面视觉 Agent）的 VPP 1.0.0 局域网网页驾驶舱：
1. 先运行 `python3 tools/cli/vpp_dev.py lookup teleop h265 jpeg bev depth detections tts actions http` 确认所有精确能力 ID、max_hz 上限与 SDK 签名。
2. 清单使用 `limits.resource_profile: "perception-small-v1"`，公开 LAN HTTP 服务命名为 "web"，前端严格使用相对路径 `./api/*` 与 `./assets/*`，写接口校验 `X-VPP-Instance`，启动后显式调用 `await runtime.ready()`。
3. 使用 `camera.left.video.h265.quarter.v1`（`robot.camera.open_video(profile="quarter")`）配合纯 Python Annex-B → fMP4 封装器在 `/api/video.mp4` 推送 30 fps 实时视频流，前端使用 MSE `<video>` 硬件解码并追赶直播边缘低延迟播放（无 HEVC MSE 支持时降级 `/api/camera.jpg`）。
4. 后端基于 `robot.teleop.session().move_for(...)` 实现离散步进（前进 1.0m、慢进 0.25m、后退 0.3m、左/右转 90°、左右平移）、急停、头控、安全预设动作（与 `robot.capabilities()` 取交集）与 TTS 喊话（80 字内）；并结合 BEV/深度实现前进 `< 0.45m` 自动防撞拦截（Auto-Brake）。
5. 前端提供高对比度顶部 HUD、第一视角实时画面（左/中/右三分线 + 2D 检测框）、BEV 避障雷达、大号步进按钮（绑定 W/A/S/D/Q/E 与 Space 急停）、一键复制 Skydive 提示词按钮。
6. 编写基于 `SimAppProcess` 的集成测试，并走完 `check`、`test-app`、`pack-app` 与 `validate` 全流程。
```

---

### Step 3：零真机自检与本地仿真试开（约 2 分钟）

依次执行静态检查、端到端仿真单测与交互式本地仿真器（如果选了路径 B，将目录替换为 `apps/my-skydive-cockpit`）：

```bash
# 1. 静态门禁检查（能力漏配、max_hz 红线、HTTP 相对路径、512 MiB 包体预算）
python3 tools/cli/vpp_dev.py check examples/skydive-cockpit

# 2. 自动化端到端仿真测试（验证 30fps fMP4 封装、90° 转向、0.32m 自动防撞、动作/TTS 与趴下保护）
python3 tools/cli/vpp_dev.py test-app examples/skydive-cockpit

# 3. 启动本地仿真器 + 可视化调试台（无需真机！）
python3 tools/cli/vpp_dev.py sim examples/skydive-cockpit --ui
```

**成功标志**：
- `check` 返回 `"ok": true` 且 `"errors": [], "warnings": []`。
- `test-app` 输出 `Ran 1 test ... OK`。
- `sim --ui` 终端会打印模拟 `:9080` 网关地址 `http://127.0.0.1:<port>/apps/skydive-cockpit/web/`。**哪怕手头没有真机，现在用 Mac 浏览器打开这个地址，就已经可以唤起 Skydive 试开仿真机器狗！**

---

### Step 4：打包 `.vbot` 并部署到实体机器狗（约 2 分钟）

```bash
# 打包生成约 24 KB 的 .vbot 安装包
python3 tools/cli/vpp_dev.py pack-app examples/skydive-cockpit --output dist/skydive-cockpit-1.0.0.vbot

# 严格校验包结构、清单与摘要
python3 tools/cli/vpp_dev.py validate dist/skydive-cockpit-1.0.0.vbot
```

**成功标志**：`validate` 返回 `"ok": true`，且生成 `dist/skydive-cockpit-1.0.0.vbot`（约 24 KB）。

按你的 VBOT 型号选择安装方式：

| 产品型号 | 安装与启动方式 |
| --- | --- |
| **`MAX` / `DEV` / `EDU`** | 通过 **Vbot 手机 App** 导入 `dist/skydive-cockpit-1.0.0.vbot` 安装并启动运行。 |
| **`DEV` / `EDU`（命令行调试）** | `scp` 上传至机器人 `/userdata/vbot/vpp-packages/` 后依次执行：<br/>`/opt/vita/vpp_cli install /userdata/vbot/vpp-packages/skydive-cockpit-1.0.0.vbot`<br/>`/opt/vita/vpp_cli run skydive-cockpit`（详见 [`skills/vpp-app-deploy/SKILL.md`](../../skills/vpp-app-deploy/SKILL.md)） |

---

### Step 5：配置 Codex / ChatGPT 桌面端启用 Skydive（约 2 分钟）

如果你使用 **Codex** 辅助开发 VPP 应用、同时希望用 **Skydive** 实时遥控网页驾驶舱（两者共用同一 ChatGPT / Codex 账号与配额池），在 macOS 上按以下 4 步完成一次性配置：

1. **升级客户端并确认权限**：确保为 macOS 及支持 Skydive 的 **ChatGPT Pro** 或 **ChatGPT Business（Premium 席位）**账号；打开 macOS ChatGPT / Codex 桌面端，点击菜单栏 **Check for Updates** 更新到最新版并彻底退出重开。
2. **开启 Skydive**：在客户端左侧边栏底部（个人头像旁）点击 **Skydive** 图标进入初始化向导。
3. **授予 3 项 macOS 系统权限**：
   - **屏幕录制（Screen Recording）**：让 Skydive 实时观察浏览器里的 30 fps 驾驶舱画面与 BEV 雷达。
   - **辅助功能（Accessibility / Device Control）**：允许 Skydive 移动光标点击按钮与触发快捷键（如未自动开启，前往 `系统设置 → 隐私与安全性 → 辅助功能` 手动勾选）。
   - **麦克风（Microphone，可选）**：用于实时语音指挥与中途打断（也可选择仅文字输入）。
4. **推荐偏好设置（`Settings → Integrations → Skydive`）**：
   - **全局快捷键**：默认 `Control + Space`（若与输入法或 Spotlight 冲突可在此修改）。
   - **操作速度（Mouse / Action Speed）**：首次遥控实体机器狗建议先选 **Balanced** 或 **Deliberate**，熟悉后再调快。
   - **Custom Instructions**：可直接粘贴驾驶舱右上角 `Copy Skydive Prompt` 复制的规则，后续每次唤起自动生效。
   - **Codex + Skydive 协同与配额提示**：开发/迭代代码用 **Codex** 在 `vbot-vpp-studio` 中完成编码、`vpp_dev.py check` 与打包；上机/仿真操控按 `Control + Space` 唤起 **Skydive** 接管浏览器。使用完毕请点击 **Stop** 或双击 `Esc` 关闭会话，避免后台监听持续消耗 Codex / ChatGPT 共享配额。

---

### Step 6：打开网页驾驶舱，唤起 OpenAI Skydive 起飞！（约 2 分钟）

> **安全前置检查**：操作前确保机器狗周围地面空旷平整，手中备好 Vbot 手机 App 或手柄以便随时接管。

1. **打开驾驶舱**：让 Mac 与机器狗处于同一局域网，用 Chrome 或 Safari 访问：
   ```text
   http://<机器人局域网IP>:9080/apps/skydive-cockpit/web/
   ```
   **成功标志**：左上绿点亮起，画面显示 30 fps 实时视频（绿色徽章 `H.265 LIVE · ~30 fps 480x270`），右上 BEV 雷达与电量/姿态正常刷新。
2. **让机器狗站立**：若顶部 HUD 显示 `POSTURE: LYING`，先点击驾驶舱左下角 **`STAND UP`**，待 HUD 变为 `POSTURE: STANDING`。
3. **复制驾驶规范**：点击右上角蓝色按钮 **`Copy Skydive Prompt`**。
4. **唤起 Skydive 并开口指挥**：按 `Control + Space` 打开 macOS OpenAI Skydive，贴入刚才复制的提示词，即可直接用自然语言试玩：
   - **场景 1（找人打招呼）**：*“帮我开机器狗往前找一下画面里的人，停在他面前点 `EXCITED_B` 开心一下，再用语音跟他说‘你好，我是 Skydive 遥控的 VBOT’。”*
   - **场景 2（语音中途打断）**：机器狗行进途中直接开口打断——*“等一下停！别往前走了，先左转 90 度看看左边椅子旁边有没有东西。”*
   - **随时急停与接管**：页面按 `Space`、Skydive 双击 `Esc`，或动一下手柄/手机 App 均可瞬间接管。

---

## 常见问题排查（FAQ）

| 现象 | 原因与解决方法 |
| --- | --- |
| 点前进/转向提示 `POSTURE_NOT_READY` | 机器狗当前处于趴下姿态，不会自动起身；先点击 **`STAND UP`** 等待站稳后再遥控。 |
| 点前进提示 `AUTO_BRAKE_BLOCKED` | 前方 BEV 或深度检测到 `< 0.45m` 障碍物，自动防撞已拦截前进；可先点 `TURN LEFT/RIGHT 90°` 或 `BACK 0.3m` 避开。 |
| 顶部显示 `JPEG 1Hz (...)` 而非 30 fps H.265 | 当前浏览器不支持 HEVC MSE 硬件解码，已自动降级保底；在 macOS 上推荐使用最新版 **Chrome** 或 **Safari** 打开。 |
| `vpp_cli run` 提示 `RESOURCE_EXHAUSTED` | 设备同时运行的 Device 应用已达 8 个并发上限；先用 `/opt/vita/vpp_cli stop <其他应用>` 停掉 1 个空闲应用后再启动。 |

---

## 下一步：继续魔改你的 VPP 应用

1. **切换更高清码率（`half` / `full`）**：如需看清远处小字，可将 `profile="quarter"` 切换为 `"half"`（`camera.left.video.h265.half.v1`，1 MiB/s 带宽上限）。
2. **加入现场听觉闭环**：声明 `audio.microphone.v1`，把机器人听到的现场人声也带回控制台。
3. **跨模态自定义表演宏**：把 `robot.actions.play(..., components="motion")` 与自定义 `expression.show()`、`ear_light.set()`、`tts.speak()` 组合成“巡检播报”“生日庆祝”等一键按钮。

如果你做出了好玩的 VPP 应用，欢迎给 [`VitaDynamics/vbot-vpp-studio`](https://github.com/VitaDynamics/vbot-vpp-studio)（[国内 CNB 镜像](https://cnb.cool/Vbot/vbot-vpp-studio)）点个 Star，并把你的演示视频与 `.vbot` 创意发到 Vbot 开发者社区！
