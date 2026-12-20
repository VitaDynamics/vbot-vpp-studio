# AGENTS.md — VBOT VPP Studio

English | [中文](AGENTS.zh-CN.md)

This repository is an **agent-native development workspace** for building, simulating, validating, and packaging **VPP 1.0.0** robot applications (`vbot_app_sdk 1.0.0`; see `docs/compatibility.md` for supported robot system versions).

## Start from the repository URL

Clone into a writable directory or reuse the user's checkout. Read this file and the relevant `skills/<name>/SKILL.md` directly, even if Windows did not create symlinks. Given a URL and a task, implement locally. Given only a URL, run `doctor` and ask what to build before creating an app. No GUI, release download or robot login is needed.

Use the repository root on Windows, Linux and macOS. In the examples, use `python`, `python3` or Windows `py -3` for CPython 3.10–3.14. If only uv is available, use `uv run --no-project --python 3.13 vpp.py` in place of `python vpp.py`. In the Windows offline bundle use `.\vpp.exe`. Keep Device code compatible with Python 3.10.

If both Python and uv are missing, use `.\tools\bootstrap.ps1 doctor` in Windows PowerShell or `sh tools/bootstrap.sh doctor` on Linux and macOS. Keep that command prefix for subsequent steps. The first run needs network access to fetch and verify uv and install Python under `.vpp/`.

Adapt the ID, topics and components in this example to the request. Edit an existing app in place. Implement the requested behavior and its tests between creation and verification.

```sh
python vpp.py doctor
python vpp.py lookup http mcp --no-recipe --format json
python vpp.py new-app my-assistant --components agent device --agent-tool --lan-page
python vpp.py verify apps/my-assistant --call app_info --delivery-report dist/delivery.json
```

`verify` checks MCP tool names and input/output schemas automatically. Only an explicit `--call` invokes a tool. Review `delivery` for verified behavior, gaps and archive details. On failure use `stage`, `code` and `hint` and withhold old artifacts.

## Golden Rules (Read Before Editing)

1. **Never guess capabilities or SDK signatures — use `vpp.py lookup` first (token-efficient 1-call lookup).**
   - Run `python vpp.py lookup --list` for a 23-line map of all domains, or `python vpp.py lookup <topics...>` (e.g. `bev depth ear_light teleop usb screen http mcp`) to get exact capability IDs, prerequisites, `max_hz` limits, exact SDK signatures/models, and runnable `recipe.py` snippets in one compact call (add `--with-guide` only when you need the matching developer guide section; do **not** read the 2,500-line developer guide or 1,000-line API index wholesale).
   - If a user requests a capability absent from `catalog/capabilities.json`, report the boundary honestly instead of inventing APIs.
2. **Always choose the minimal application profile and minimal capability set.**
   - Use `--components agent` for conversation skills, `--components device` for on-robot programs, or `--components agent device` for both.
   - Add `--agent-tool` when the Agent calls a Device tool and `--lan-page` for a Device LAN page. For S100 hardware codecs, use the dedicated skill.
   - Camera capability selection: use `camera.jpeg.v1` (`robot.camera.capture_jpeg()`, 1 Hz limit) for **photo / snapshot / low-frequency still-image** apps; use `camera.{left|right}.video.h265*.v1` (`robot.camera.open_video()`, optionally paired with `codec.vpu.v1` for hardware decode) for **video / live-streaming / recording / continuous visual** tasks — never poll JPEG capture to emulate video.
   - Action & expression composition: check `catalog/actions.json` for the 22 default preset names and intersect with `await robot.capabilities(ctx)` at runtime; `robot.expression.show()` accepts preset name strings only (never pass numeric IDs). Use `components="motion"` on `robot.actions.play()` when mixing custom expressions, ear lights, or audio, or when building random sequences.
   - `max_hz` limits: never pass `max_hz` above a capability's `max_hz` in `catalog/capabilities.json` (the host rejects out-of-range values with `AppError("BAD_REQUEST")` instead of clamping), and never pass `max_hz` to capabilities with `supports_max_hz_downsample: false` (events, H.265, microphone, remote utterances).
   - Public LAN HTTP convention: name the service `"web"` in `manifest.json` (`/apps/<app_id>/web/`), mount frontend entry on `GET /`, static files on `/assets/*`, backend APIs on `/api/*`, and use relative `./api/...` & `./assets/...` URLs in frontend code (never root-absolute `/api/...`).
   - Upgrade & data boundary: VPP 1.0.0 does **not** support lossless in-place upgrades; upgrading does not preserve `/data`, and uninstalling + reinstalling cannot restore prior `/data`.
   - Package size limit: the final `.vbot` archive must not exceed **512 MiB** (unpacked payload `<= 1 GiB`, `<= 10,000` files, path `<= 256` chars, metadata `<= 1 MiB`); checked proactively by `vpp_dev.py check` and enforced by `pack-app` & `validate`.
3. **Place user-generated apps under `apps/<app_id>/` and built archives under `dist/`.**
   - Do not modify `sdk/python/vbot_app_sdk/` or `tools/packager/` when building an application.
4. **Run `python vpp.py verify apps/<app_id>` before delivery.** Use the app's actual tool name and arguments with `--call` when appropriate. Keep automation headless. Avoid `dev` and unbounded `sim`.
   - Require exit zero and JSON `ok: true`. Report source, behavior assertions, simulation status, gaps, package path, bytes and SHA-256. Add focused tests for the requested behavior. Pure Agent apps have no Device process. Native helpers and physical effects need separate hardware checks.
   - On failure, fix the reported `stage` and rerun. Never deliver an old archive as a new success. Only deploy when explicitly requested.

5. **Review the payload.** Run `python vpp.py check apps/<app_id> --files` and inspect configuration, private files and logs. Share only the simulation summary by default. Keep raw tool results and detailed reports local. Repair missing dependencies with `python vpp.py doctor --repair`.

## Task Routing (Skills)

| User Intent | Skill to Read First |
| --- | --- |
| Check workstation, cross-platform setup, or offline SDK setup | [skills/vpp-workspace-setup/SKILL.md](skills/vpp-workspace-setup/SKILL.md) |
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
