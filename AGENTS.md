# AGENTS.md — VBOT VPP Studio

English | [中文](AGENTS.zh-CN.md)

This repository is an **agent-native development workspace** for building, simulating, validating, and packaging **VPP 1.0.0** robot applications (`vbot_app_sdk 1.0.0`; see `docs/compatibility.md` for supported robot system versions).

## Golden Rules (Read Before Editing)

1. **Never guess capabilities or SDK signatures — use `vpp_dev.py lookup` first (token-efficient 1-call lookup).**
   - Run `python3 tools/cli/vpp_dev.py lookup --list` for a 23-line map of all domains, or `python3 tools/cli/vpp_dev.py lookup <topics...>` (e.g. `bev depth ear_light teleop usb screen http mcp`) to get exact capability IDs, prerequisites, `max_hz` limits, exact SDK signatures/models, and runnable `recipe.py` snippets in one compact call (add `--with-guide` only when you need the matching developer guide section; do **not** read the 2,500-line developer guide or 1,000-line API index wholesale).
   - If a user requests a capability absent from `catalog/capabilities.json`, report the boundary honestly instead of inventing APIs.
2. **Always choose the minimal application profile and minimal capability set.**
   - Pure conversation workflow -> `templates/skill-only-app` (`agent-content-v1`, no Python process).
   - Local UI / media / sensor automation -> `templates/device-web-app` (`python310-s100-v1`, explicit `await runtime.ready()`).
   - Voice-driven robot tools -> `templates/agent-mcp-app` (`python310-s100-v1`, `SKILL.md` + `contracts/mcp-tools.json`).
   - Hardware H.265/H.264 decode -> `templates/vpu-codec-app` (`codec.vpu.v1` + `components.device.executables`).
   - Camera capability selection: use `camera.jpeg.v1` (`robot.camera.capture_jpeg()`, 1 Hz limit) for **photo / snapshot / low-frequency still-image** apps; use `camera.{left|right}.video.h265*.v1` (`robot.camera.open_video()`, optionally paired with `codec.vpu.v1` for hardware decode) for **video / live-streaming / recording / continuous visual** tasks — never poll JPEG capture to emulate video.
   - Action & expression composition: check `catalog/actions.json` for the 22 default preset names and intersect with `await robot.capabilities(ctx)` at runtime; `robot.expression.show()` accepts preset name strings only (never pass numeric IDs). Use `components="motion"` on `robot.actions.play()` when mixing custom expressions, ear lights, or audio, or when building random sequences.
   - `max_hz` limits: never pass `max_hz` above a capability's `max_hz` in `catalog/capabilities.json` (the host rejects out-of-range values with `AppError("BAD_REQUEST")` instead of clamping), and never pass `max_hz` to capabilities with `supports_max_hz_downsample: false` (events, H.265, microphone, remote utterances).
   - Public LAN HTTP convention: name the service `"web"` in `manifest.json` (`/apps/<app_id>/web/`), mount frontend entry on `GET /`, static files on `/assets/*`, backend APIs on `/api/*`, and use relative `./api/...` & `./assets/...` URLs in frontend code (never root-absolute `/api/...`).
   - Upgrade & data boundary: VPP 1.0.0 does **not** support lossless in-place upgrades; upgrading does not preserve `/data`, and uninstalling + reinstalling cannot restore prior `/data`.
   - Package size limit: the final `.vbot` archive must not exceed **512 MiB** (unpacked payload `<= 1 GiB`, `<= 10,000` files, path `<= 256` chars, metadata `<= 1 MiB`); checked proactively by `vpp_dev.py check` and enforced by `pack-app` & `validate`.
3. **Place user-generated apps under `apps/<app_id>/` and built archives under `dist/`.**
   - Do not modify `sdk/python/vbot_app_sdk/` or `tools/packager/` when building an application.
4. **Verify before claiming completion.**
   - Run static checks: `python3 tools/cli/vpp_dev.py check apps/<app_id>`
   - Run local simulation tests via `simulator.mock_runtime.MockVppHost` or `python3 tools/cli/vpp_dev.py sim apps/<app_id>`
   - Pack and validate: `python3 tools/cli/vpp_dev.py pack-app apps/<app_id> --output dist/<app_id>-1.0.0.vbot` and `python3 tools/cli/vpp_dev.py validate dist/<app_id>-1.0.0.vbot`

## Task Routing (Skills)

| User Intent | Skill to Read First |
| --- | --- |
| Check workstation, Python 3.10 venv, or offline SDK setup | [skills/vpp-workspace-setup/SKILL.md](skills/vpp-workspace-setup/SKILL.md) |
| Evaluate feasibility, pick app profile, design manifest & capabilities | [skills/vpp-app-architect/SKILL.md](skills/vpp-app-architect/SKILL.md) |
| Scaffold and implement a VPP app (code, MCP contract, SKILL.md, Web UI) | [skills/vpp-app-builder/SKILL.md](skills/vpp-app-builder/SKILL.md) |
| Simulate locally, write tests, run static checks, pack & validate `.vbot` | [skills/vpp-app-verify/SKILL.md](skills/vpp-app-verify/SKILL.md) |
| Upload, install, run, debug, and upgrade `.vbot` on a real robot | [skills/vpp-app-deploy/SKILL.md](skills/vpp-app-deploy/SKILL.md) |
| Build S100 hardware VPU H.264/H.265 codec native helpers (`codec.vpu.v1`) | [skills/vpp-vpu-codec/SKILL.md](skills/vpp-vpu-codec/SKILL.md) |

## Machine-Readable Truth Sources

- `catalog/capabilities.json` — All supported VPP 1.0.0 capabilities, prerequisites, and bandwidth limits.
- `catalog/actions.json` — Default 22 preset actions and expressions (preset names only, no numeric IDs).
- `catalog/sdk-api-index.json` — Public `vbot_app_sdk` classes, methods, and typed `models`.
- `catalog/error-codes.json` — Standard `AppError.code` taxonomy.
- `catalog/runtime-packages.json` — Pre-installed Python 3.10 packages on device.
- `schemas/manifest.v1.0.0.schema.json` & `schemas/mcp-tools.schema.json` — Strict JSON Schemas.
- `docs/guides/vpp-sdk-developer-guide.md` — Full developer guide with end-to-end examples.
- `CONTRIBUTING.md` — 8-layer capability & documentation maintenance standard (follow when adding new capabilities to this repo).
