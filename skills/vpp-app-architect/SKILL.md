---
name: vpp-app-architect
description: Analyze a user's robot app idea against catalog/capabilities.json, decide feasibility and boundaries, select the minimal VPP 1.0.0 app profile (device-web-app, agent-mcp-app, skill-only-app, or vpu-codec-app), and design manifest.json.
---

# VPP App Architect

1. **Run `python3 tools/cli/vpp_dev.py lookup <topics...>` (or `--list`) first.** Never read the full 2,500-line developer guide wholesale; query only the needed capabilities to confirm exact IDs, prerequisites, `max_hz` limits, and `recipe` paths. Never promise capabilities absent from `catalog/capabilities.json`.
2. **Choose the minimal application category**:
   - Prompt/conversation orchestration only -> `skill-only-app` (`agent-content-v1`, empty capabilities).
   - Browser dashboard, local media/USB player, autonomous sensor monitor -> `device-web-app` (`python310-s100-v1`).
   - Voice-assistant-triggered robot tools -> `agent-mcp-app` (`python310-s100-v1`, requires both 1 Skill and `internal_mcp`).
   - Direct S100 hardware video decode/encode -> `vpu-codec-app` (`codec.vpu.v1` + `components.device.executables`).
   - Dual-service (both LAN HTTP and internal MCP) is supported: at most 1 public HTTP service + 1 internal MCP service per app.
3. **Compute minimal capability set & prerequisites**:
   - Add every `requires` dependency declared in `catalog/capabilities.json` (e.g., `device.data.v1` for states/events/queries, `device.streams.v1` for camera/mic/remote audio, `display.image.v1` for slideshow/GIF/transition, `audio.file.v1` for file volume/continue, `services.http.v1` for public HTTP).
   - **Camera selection rule**: choose `camera.jpeg.v1` (`robot.camera.capture_jpeg()`, 1 Hz limit) for **photo / snapshot / low-frequency still-image** apps; choose `camera.{left|right}.video.h265[.{half|quarter}].v1` (`robot.camera.open_video()`) for **video / live streaming / recording / continuous visual** tasks (pair with `codec.vpu.v1` when decoded pixel frames are needed). Never use JPEG capture for continuous video.
   - **Action & expression rule**: consult `catalog/actions.json` for the 22 default preset names (intersect with `await robot.capabilities(ctx)` at runtime). `robot.expression.show()` accepts preset name strings only (no numeric IDs). For standalone motion, cross-modal mix-and-match, or random sequences, use `actions.play(..., components="motion")` paired with `expression.show()`, `ear_light.set()`, and audio/TTS.
   - Put non-essential capabilities (e.g., `network.internet.v1` or optional sensors) into `optional_capabilities` with graceful fallback.
4. **Pick `limits.resource_profile` & check `.vbot` package budget**:
   - `perception-small-v1` whenever `camera.jpeg.v1`, H.265 streams, `perception.bev_map.v1`, `perception.depth.v1`, or `codec.vpu.v1` are declared.
   - `audio-small-v1` for audio/screen/video/interaction apps.
   - `device-state-small-v1` for lightweight telemetry-only apps.
   - **Package budget**: final `.vbot` archive `<= 512 MiB`, unpacked payload `<= 1 GiB`, `<= 10,000` files, single path `<= 256` chars, metadata `<= 1 MiB`. Flag feasibility upfront if the user wants to bundle large model weights or heavy media assets.
5. **Enforce manifest rules**:
   - Use `"spec_version": "1.0.0"`. Never add legacy `"startup"` fields.
   - `device/requirements.lock` must be `mcp==1.30.0` iff `internal_mcp` is declared; otherwise empty/comments only.
