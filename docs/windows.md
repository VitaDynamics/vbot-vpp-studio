# Windows x64 quickstart

English | [Simplified Chinese](windows.zh-CN.md)

**[Download for Windows x64 (v1.1.1 · ZIP)](https://github.com/VitaDynamics/vbot-vpp-studio/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip)** · [Mirror in mainland China](https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.1.1/vbot-vpp-studio-windows-x64.zip) · [Release notes and checksum](https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.1.1)

## Offline distribution

The workspace and simulator start in English. To switch to Simplified Chinese, use the language menu at the top of either page. Your browser saves this preference for both pages when cookies are enabled. Switching languages leaves running simulations and app data intact.

1. Extract the entire `vbot-vpp-studio-windows-x64.zip` to a writable local directory. Keep all subdirectories including `runtime`. No administrator access, WSL, Docker, Git or system Python is required. The repository source ZIP omits the runtime.
2. Open the extracted `vbot-vpp-studio` folder and double-click **VPP Studio.exe** or run `.\vpp.exe studio`. Keep the console open. If the browser does not open automatically, use the loopback URL printed there. Select **Diagnostics** to check dependencies, simulator communication, image transfer, packaging and validation.
3. Enter `photo-album` as the application ID. Select Agent for conversation skills, Device for on-robot Python, or both. Review the file tree and create the project. Open the entire workspace in your editor or coding agent. Edit files in `apps/photo-album`. To import an existing project, copy it to `apps/<app_id>` and refresh the list.
4. For projects with Device, start simulation and open the debugger. If you included a LAN status page, change the simulated battery level and refresh the status endpoint in the app preview. For Agent alone, skip to the next step. Restart the simulation after edits. Only run trusted projects. Simulation and app tests execute code with your user privileges.
5. Choose **Build and validate**. Take the `.vbot` from `dist` and install through the Vbot mobile app. DEV and EDU owners may also use the device CLI. See [compatibility](compatibility.md).
6. Stop the simulator and press Ctrl+C in the console to quit. When upgrading, extract to a fresh directory and copy your apps and archives.

The project list supports search by name or ID when multiple projects exist. Use the session history to check recent actions and inspect the output of each action. The [debugger](../simulator/web_preview/README.md) can filter events and export reports.

## Project details

Select a project name to expand it. Studio opens the panel automatically after starting a simulation or building a package.

- The console shows the last 120 lines of startup messages, standard output and errors. Pause scrolling or copy the log. Logs are kept for the current Studio session.
- Restart checks the edited source before stopping the active run. If the check fails the previous run continues. A successful restart resets simulated state and temporary data and reconnects the open debugger tab. Reopen the LAN page from the app preview link.
- Projects with a `tests/` directory can run their unit tests independently. Inspect or copy results without creating a package.
- After a build, locate the most recent `.vbot` in Windows Explorer or copy its path or build-time SHA-256 digest.

The debugger previews the **854×480 landscape** display. Drop a local image on the screen or select it from the file picker. Compare contain and center-crop modes, then return to live output. Local preview keeps the file in the browser and leaves the project unchanged.

## PowerShell and coding agents

Run from the extracted directory. Skip project creation if you already used the UI.

```powershell
.\vpp.exe doctor
.\vpp.exe lookup screen http
.\vpp.exe new-app photo-album --components agent device --agent-tool --lan-page
.\vpp.exe verify apps/photo-album --call app_info
.\vpp.exe dev apps/photo-album
# Stop with Ctrl+C or build from a second terminal
.\vpp.exe build apps/photo-album
.\vpp.exe validate dist/photo-album-1.0.0.vbot
```

`dev` checks the app and opens the debugger. Use `--no-browser` to suppress automatic opening. For unattended simulation use `sim apps/photo-album --duration 2 --report report.json`. Select one component with `--components agent` or `--components device`. When you select both, add `--agent-tool` to connect Agent to a read-only Device tool. Test it with `sim apps/photo-album --call app_info`. Device can optionally include a LAN status page with `--lan-page`. Agent-only projects go directly to `build`. Existing `--template` commands remain available.

`build` checks the app, runs an existing `tests/` suite, packs and validates. It reports the output path, SHA-256 and whether a test directory was present. Use `test-app` separately to require a test directory. A previous archive is replaced only after the staged package validates.

## Compatibility and troubleshooting

- The offline bundle includes Python 3.13, Windows dependencies, FLAC and Zstd. The device still runs Python 3.10. The checker targets 3.10 grammar and flags possibly missing modules. Dynamic imports and some standard library differences require runtime tests. Access files through `runtime.resources`, `runtime.data` and `runtime.temp`. The desktop interpreter stays outside the app.
- Simulator IPC uses ephemeral ports on `127.0.0.1` and per-run credentials. Simulated hardware readings and media are for development. The VPU template requires a [real AArch64 helper](../templates/vpu-codec-app/dev/README.md) before packaging and device testing for hardware effects.
- For long paths or OneDrive sharing errors, move to a short local path such as `C:\VPP` and ensure all assets are downloaded. Avoid symbolic links, junctions and filenames differing only in case.

## Source checkout

For a repository URL and task, start with [AGENTS.md](../AGENTS.md). Use CPython 3.10–3.14 on Windows x64 or `uv run --no-project --python 3.13 vpp.py doctor`. Studio prepares `.vpp/` automatically. Optional FLAC and Zstd compression needs native libraries. Read `skills/` directly when symlinks are unavailable.

```powershell
py -3 vpp.py doctor
py -3 vpp.py verify templates/device-web-app
```
