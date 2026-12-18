# Build a VBOT Embodied Cockpit for OpenAI Skydive in 10 Minutes

<p align="center">English | <a href="skydive-teleop-cockpit.zh-CN.md">中文</a></p>

> **What you will build**: A **24 KB** LAN VPP web cockpit (`examples/skydive-cockpit`) that lets **OpenAI Skydive** pilot a physical VBOT quadruped in real time over **30 fps H.265 video + LiDAR BEV radar**—with **zero custom bridge scripts** and **zero macOS client plugins**.
>
> **Who it is for**: Anyone comfortable running basic terminal commands. **No physical robot required to start**—Step 3 lets you run the cockpit in the built-in local simulator and let Skydive drive a virtual robot first.
>
> **Target versions**: VPP 1.0.0 / `vbot_app_sdk 1.0.0` / Python 3.10+ / macOS ChatGPT desktop app (Skydive).

---

## Before You Start: 1-Minute Visual Overview

### 1. End-to-End Loop

```mermaid
flowchart LR
    A["1. You Speak to Mac<br/>(Interruptible Mid-Sentence)"] --> B["2. OpenAI Skydive<br/>Live Desktop Video + Voice"]
    B -->|"3. Clicks / W A S D Q E / Space"| C["4. Mac Browser Cockpit<br/>http://robot-ip:9080/apps/skydive-cockpit/web/"]
    C -->|"5. Discrete Step / Stop / Action / TTS"| D["6. On-Robot VPP App<br/>examples/skydive-cockpit (24 KB)"]
    D -->|"30fps H.265 Video + BEV Radar + 2D Boxes"| C
    D -->|"Teleop + <0.45m Auto-Brake + Actions/TTS"| E["7. Physical VBOT Robot"]
```

### 2. 10-Minute Roadmap

```mermaid
flowchart LR
    S1["Step 1<br/>Clone vbot-vpp-studio<br/>(1 min)"] --> S2["Step 2<br/>Use Reference App or<br/>1-Prompt Coding Agent (3 min)"]
    S2 --> S3["Step 3<br/>Static Check + Zero-Hardware<br/>Local Simulator (2 min)"]
    S3 --> S4["Step 4<br/>Pack .vbot & Install<br/>on VBOT Robot (2 min)"]
    S4 --> S5["Step 5<br/>Open Browser Cockpit &<br/>Wake Skydive (2 min)"]
```

### 3. Cockpit Layout (Why Agent-Native UI Beats Drag Joysticks)

Drag-based virtual joysticks are brittle for desktop visual agents. `skydive-cockpit` organizes the screen into 4 clear zones tailored for continuous video reading:

```mermaid
flowchart TB
    HUD["Top HUD Bar: POSTURE STANDING | TELEOP READY | LAST CMD DONE | BATTERY | Copy Skydive Prompt"]
    subgraph MAIN["Two-Column Cockpit"]
      direction LR
      subgraph LEFT["Left: 30 fps Live Vision"]
        L1["Clearance Light: FRONT CLEAR 1.59m (Green) / OBSTACLE 0.38m (Red)"]
        L2["30fps H.265 FPV Video + LEFT/CENTER/RIGHT Guides + Yellow 2D Detection Boxes"]
      end
      subgraph RIGHT["Right: Radar + Discrete Drive + Interaction"]
        R1["BEV Obstacle Radar + Auto-Brake (<0.45m) Toggle"]
        R2["Red STOP ALL (Space) + 3×3 Step Pad (Forward 1.0m / Turn 90° / Stand & Lie) + Head Row"]
        R3["7 Curated Safe Preset Actions/Expressions + 80-Char TTS Voice Box"]
      end
    end
    HUD --> MAIN
```

- **Bounded discrete steps**: `teleop_session.move_for()` turns every click (`FORWARD 1.0m`, `TURN LEFT 90°`) into a crisp step that stops automatically.
- **Two-layer safety floor**: On-robot `< 0.45m` BEV/depth auto-brake every 220 ms + VPP Teleop's native 200 ms auto-zero watchdog, 1 s disconnect release, and instant gamepad/mobile-app override (`TELEOP_PREEMPTED`), paired with Skydive's double-`Esc` kill switch.

---

## Step-by-Step Walkthrough

### Step 1: Clone `vbot-vpp-studio` (~1 min)

```bash
git clone https://github.com/VitaDynamics/vbot-vpp-studio.git
# Mainland China mirror: git clone https://cnb.cool/Vbot/vbot-vpp-studio.git
cd vbot-vpp-studio
```

> Static checks and `.vbot` packaging need only Python 3.10+ stdlib. For the local simulator in Step 3, follow [`sdk/README.md`](../../sdk/README.md) to set up the offline Python 3.10 `.venv`.

**Success check**: `python3 tools/cli/vpp_dev.py doctor` prints environment diagnostics cleanly.

---

### Step 2: Choose Your Path — Reference App or 1-Prompt Coding Agent (~3 min)

#### Option A (Fastest): Use the Verified Reference App

[`examples/skydive-cockpit/`](../../examples/skydive-cockpit/) is ready to simulate, pack, and deploy—jump straight to **Step 3**:

| Module | Responsibility |
| --- | --- |
| [`manifest.json`](../../examples/skydive-cockpit/manifest.json) | Declares `perception-small-v1`, `services.web`, required capabilities (H.265 video, Teleop, operations, TTS, battery, posture), and optional perception/JPEG fallback. |
| [`device/hevc_fmp4.py`](../../examples/skydive-cockpit/device/hevc_fmp4.py) & [`device/perception.py`](../../examples/skydive-cockpit/device/perception.py) | Zero-dependency pure-Python Annex-B H.265 → single-frame fMP4 remuxer (`~30 fps / ~65 KB/s`), enabling native MSE hardware HEVC decode over plain LAN `http://`. |
| [`device/controller.py`](../../examples/skydive-cockpit/device/controller.py) | Bounded discrete steps (`1.0m` forward, `0.25m` creep, `90°` turns, strafe, back), `< 0.45m` sliced auto-brake, emergency stop, head control, curated safe actions, and TTS. |
| [`resources/web/`](../../examples/skydive-cockpit/resources/web/) | Strictly relative `./api/*` & `./assets/*` UI with live-edge MSE playback, automatic JPEG fallback, keyboard shortcuts, and one-click Skydive prompt copy. |

#### Option B (Experience Agent-Native Dev): Build from Scratch in 1 Prompt

```bash
python3 tools/cli/vpp_dev.py new-app my-skydive-cockpit \
  --template device-web-app \
  --output apps/my-skydive-cockpit
```

Open `vbot-vpp-studio` in **Claude Code, Cursor, Codex, or Antigravity** and paste:

```text
Build a VPP 1.0.0 LAN Web application in apps/my-skydive-cockpit designed for OpenAI Skydive (desktop visual agent) to pilot a VBOT robot safely:
1. Run `python3 tools/cli/vpp_dev.py lookup teleop h265 jpeg bev depth detections tts actions http` first.
2. Use `limits.resource_profile: "perception-small-v1"` and public LAN HTTP service named "web" (strictly relative `./api/*` and `./assets/*` URLs, `X-VPP-Instance` check on writes, explicit `await runtime.ready()`).
3. Stream 30 fps live FPV video from `camera.left.video.h265.quarter.v1` (`robot.camera.open_video(profile="quarter")`) via a pure-Python Annex-B → fMP4 remuxer (`/api/video.mp4`) played in browser MSE (`<video>`), with optional on-demand `camera.jpeg.v1` fallback/snapshot.
4. Implement discrete step buttons backed by `robot.teleop.session().move_for(...)` (forward 1.0m, creep 0.25m, back 0.3m, turn left/right 90°, strafe), keyboard W/A/S/D/Q/E + Space emergency stop, and an on-robot auto-brake (< 0.45m from BEV/depth) that blocks forward commands.
5. Stream telemetry, 2D detections, and a downsampled BEV radar over SSE `/api/events`, expose safe preset actions from `catalog/actions.json` intersected with `robot.capabilities()`, head controls, and TTS `/api/speak`.
6. Add unit tests using `SimAppProcess`, then run `check`, `test-app`, `pack-app`, and `validate`.
```

---

### Step 3: Static Check & Zero-Hardware Local Simulation (~2 min)

```bash
# 1. Static check (capabilities, max_hz bounds, relative HTTP URLs, 512 MiB package budget)
python3 tools/cli/vpp_dev.py check examples/skydive-cockpit

# 2. Automated end-to-end simulation test (fMP4, 90° turn, 0.32m auto-brake, actions, TTS, posture guard)
python3 tools/cli/vpp_dev.py test-app examples/skydive-cockpit

# 3. Launch local simulator + interactive visual debugger (no robot needed!)
python3 tools/cli/vpp_dev.py sim examples/skydive-cockpit --ui
```

**Success check**: `check` reports `"ok": true` with zero warnings, `test-app` prints `OK`, and `sim --ui` prints a local gateway URL (`http://127.0.0.1:<port>/apps/skydive-cockpit/web/`) where you can already let Skydive practice driving the virtual robot.

---

### Step 4: Pack `.vbot` & Deploy to Your Robot (~2 min)

```bash
python3 tools/cli/vpp_dev.py pack-app examples/skydive-cockpit --output dist/skydive-cockpit-1.0.0.vbot
python3 tools/cli/vpp_dev.py validate dist/skydive-cockpit-1.0.0.vbot
```

**Success check**: `validate` returns `"ok": true` and produces `dist/skydive-cockpit-1.0.0.vbot` (~24 KB).

| Robot SKU | Installation & Start Method |
| --- | --- |
| **`MAX` / `DEV` / `EDU`** | Install and start `dist/skydive-cockpit-1.0.0.vbot` via the **Vbot mobile app**. |
| **`DEV` / `EDU` (CLI)** | Upload via `scp` to `/userdata/vbot/vpp-packages/`, then run `/opt/vita/vpp_cli install ...` and `/opt/vita/vpp_cli run skydive-cockpit` (see [`skills/vpp-app-deploy/SKILL.md`](../../skills/vpp-app-deploy/SKILL.md)). |

---

### Step 5: Configure Codex / ChatGPT Desktop App for Skydive (~2 min)

If you develop VPP apps with **Codex** and want to pair it with **Skydive** for live robot piloting (both share your unified ChatGPT / Codex workspace allowance), complete this one-time macOS setup:

1. **Check plan & update app**: Use macOS with an eligible **ChatGPT Pro** or **ChatGPT Business (Premium seat)** account. In the ChatGPT / Codex desktop app menu bar, click **Check for Updates**, install any update, and fully quit and reopen the app.
2. **Initialize Skydive**: Click the **Skydive** icon in the bottom-left sidebar (next to your profile) to launch setup.
3. **Grant macOS system permissions**:
   - **Screen Recording**: Lets Skydive watch the live 30 fps cockpit video and BEV radar.
   - **Accessibility (Device Control)**: Lets Skydive click discrete drive buttons and press shortcuts (if not toggled automatically, enable it under **System Settings → Privacy & Security → Accessibility**).
   - **Microphone (optional)**: Enables voice commands and mid-sentence interruption (you can also type instead).
4. **Recommended preferences (`Settings → Integrations → Skydive`)**:
   - **Shortcut**: Default is `Control + Space` (remap here if it conflicts with Spotlight or input switching).
   - **Mouse / Action Speed**: Start with **Balanced** or **Deliberate** on your first physical robot run.
   - **Custom Instructions**: Paste the rules from the cockpit's **Copy Skydive Prompt** button so every session starts with robot safety rules preloaded.
   - **Codex + Skydive workflow & quota tip**: Use **Codex** inside `vbot-vpp-studio` to build, check, and pack your app; press `Control + Space` to hand the browser cockpit to **Skydive**. Always click **Stop** or double-press `Esc` when finished so idle listening doesn't consume your shared Codex / ChatGPT quota.

---

### Step 6: Open the Cockpit & Launch OpenAI Skydive (~2 min)

> **Safety prerequisite**: Place the robot in a clear open space and keep your Vbot mobile app or gamepad within reach.

1. Open `http://<robot-ip>:9080/apps/skydive-cockpit/web/` in Chrome or Safari on your Mac (same LAN).
   **Success check**: Green `H.265 LIVE · ~30 fps 480x270` badge, smooth live FPV video, and updating BEV radar / battery / posture HUD.
2. If the top HUD shows `POSTURE: LYING`, click **`STAND UP`** and wait for `POSTURE: STANDING`.
3. Click **`Copy Skydive Prompt`** in the top-right corner.
4. Press `Control + Space` to wake **OpenAI Skydive**, paste the prompt, and try speaking:
   - *"Drive the robot forward to find the person in view, stop safely in front of them, trigger `EXCITED_B`, and say hello via TTS."*
   - **Mid-sentence interruption**: *"Wait—stop! Turn left 90 degrees first and check what's next to the chair."*
   - **Instant override**: Press `Space`, double-`Esc` in Skydive, or move the physical gamepad / mobile app at any time.

---

## Troubleshooting FAQ

| Symptom | Cause & Fix |
| --- | --- |
| Move fails with `POSTURE_NOT_READY` | The robot is lying down and teleop never stands up automatically; click **`STAND UP`** first. |
| Forward fails with `AUTO_BRAKE_BLOCKED` | Front BEV/depth sees an obstacle `< 0.45m` ahead; click `TURN LEFT/RIGHT 90°` or `BACK 0.3m` first. |
| Badge shows `JPEG 1Hz (...)` | Browser lacks HEVC MSE support and fell back automatically; use latest **Chrome** or **Safari** on macOS. |
| `vpp_cli run` returns `RESOURCE_EXHAUSTED` | The robot already has 8 active Device apps running; stop an idle app via `/opt/vita/vpp_cli stop <app_id>`. |

---

## Next Ideas to Extend Your Cockpit

- **Higher-Resolution H.265 (`half` / `full`)**: Switch `profile="quarter"` to `"half"` (`camera.left.video.h265.half.v1`, 1 MiB/s) when you need sharper text reading in the room.
- **Two-Way Room Audio**: Add `audio.microphone.v1` so you can also hear what people in the room say back to the robot.
- **Custom Multi-Modal Routines**: Mix `actions.play(..., components="motion")` with custom `expression.show()` + `ear_light.set()` + `tts.speak()` buttons for your own scenarios.

Built something cool with VPP? Star [`VitaDynamics/vbot-vpp-studio`](https://github.com/VitaDynamics/vbot-vpp-studio) and share your demo with the VBOT developer community!
