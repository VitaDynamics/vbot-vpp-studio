---
name: vpp-app-builder
description: Scaffold a new VPP 1.0.0 application under apps/<app_id>/ from templates/, implement async business logic using exact signatures from catalog/sdk-api-index.json and recipes/, and keep manifest.json, contracts/mcp-tools.json, and SKILL.md strictly synchronized.
---

# VPP App Builder

1. **Scaffold from template** (never hand-write boilerplate from scratch):
   ```bash
   python3 tools/cli/vpp_dev.py new-app <app_id> --template <template> --output apps/<app_id>
   ```
2. **Run `python3 tools/cli/vpp_dev.py lookup <topics...>`** before writing code (add `--with-guide` only if extra prose is needed):
   - Gets exact capability IDs, `max_hz` limits, exact SDK parameter names (e.g., `robot.motion.head(pitch, yaw, task_id, context, duration_ms=...)` uses positional or `context=`, not `ctx=`), model fields, 27 action/expression preset names, and the matching runnable `recipe.py` in a single compact call.
   - For actions & expressions, pick preset names from `catalog/actions.json` intersected with `await robot.capabilities(ctx)`; pass `components="motion"` to `robot.actions.play()` when freely combining custom `expression.show(name)` / `ear_light.set(...)` / audio or building random sequences; never pass numeric IDs to `robot.expression.show()`.
   - For `max_hz` on `watch()` / `open_bev_map()` / `open_depth()` / `data.subscribe()` / `streams.open()`, always stay within `(0, max_hz]` from `catalog/capabilities.json` (exceeding throws `BAD_REQUEST`, never clamps) and omit `max_hz` on capabilities where `supports_max_hz_downsample` is `false`.
   - For long-running robot effects/playback in MCP handlers, run work in background `asyncio.create_task` and return quickly with `task_id` + status; provide status/stop tools and wire `on_shutdown`.
   - Always call `await runtime.ready()` in Device-only apps and any app exposing a public LAN HTTP service (bind HTTP socket first, then call `ready()`).
   - **Public LAN HTTP naming & routing standard**: name the public HTTP service `"web"` in `manifest.json` (external URL `/apps/<app_id>/web/`); serve the frontend entry on `GET /`, static files on `/assets/*`, and backend JSON/SSE endpoints on `/api/*` (write endpoints validate `X-VPP-Instance` and return `409 STALE_INSTANCE` on mismatch). In HTML/JS/CSS, **always use relative `./api/...` and `./assets/...` paths**—never hardcode root-absolute `/api/...` or `/assets/...` (caught statically by `vpp_dev.py check`).
   - Keep `contracts/mcp-tools.json` identical to runtime `TOOLS` (`additionalProperties: false` on every `inputSchema`).
   - Keep `agent/skills/<skill-name>/SKILL.md` frontmatter `name:` identical to `<skill-name>` and total size + tool mapping under 64 KiB.
   - Never block the `asyncio` event loop with `time.sleep` or blocking network/disk calls; never swallow `asyncio.CancelledError`.
3. **Persist state safely** under `runtime.data` via temp-file + `os.replace()` atomic writes. Note that VPP 1.0.0 does **not** preserve `/data` across upgrades or uninstall/reinstall; for apps storing important user data, provide an explicit export/import endpoint (e.g., `./api/export` & `./api/import`) or inform the user.
4. Proceed immediately to `vpp-app-verify` before finishing.
