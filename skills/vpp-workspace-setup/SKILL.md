---
name: vpp-workspace-setup
description: Prepare a VPP Studio source checkout on Windows, Linux or macOS, verify the local simulator, or troubleshoot offline dependencies without connecting to a robot.
---

# VPP Workspace Setup

1. Clone the supplied repository URL into a writable directory or reuse an existing checkout. Work from its root. Read `AGENTS.md` and the relevant `skills/` files directly if symlinks are missing. If the user supplied only a link, check the environment before asking for the app's behavior.
2. Run `python vpp.py doctor`. Use the same prefix for every subsequent command. Choose an available interpreter as follows.

   | Local environment | Command |
   | --- | --- |
   | CPython 3.10–3.14 with venv and pip | `python vpp.py doctor` or `python3 vpp.py doctor` |
   | Windows Python launcher | `py -3 vpp.py doctor` |
   | uv available, even without Python | `uv run --no-project --python 3.13 vpp.py doctor` |
   | Neither Python nor uv on Windows x64 | `.\tools\bootstrap.ps1 doctor` in PowerShell |
   | Neither Python nor uv on Linux or macOS | `sh tools/bootstrap.sh doctor` with curl, unzip and sha256sum or shasum |
   | Extracted Windows offline bundle | `.\vpp.exe doctor` |

   The source launcher creates an isolated environment under `.vpp/` with uv when available or venv and pip otherwise. It installs binary wheels checked against `sdk/requirements-studio.lock`. It reuses the environment when the lock and interpreter location match. The CLI injects the SDK from `sdk/python/`. No activation, system packages, separate SDK download, WSL, Docker, browser or device access is needed. Keep application code compatible with Python 3.10.
3. Require exit zero and `ok: true`. Check the diagnostic JSON for dependencies, transport, image transfer and pack/validate. Setup progress goes to stderr. A missing discovery link is harmless if `skills/` is readable. Avoid running the full Studio test suite during routine app development.
4. If setup fails, read stderr and the JSON. If an import is missing in a previously prepared checkout, run `python vpp.py doctor --repair` once with the same launcher. It reinstalls hash-locked wheels in the managed environment. For the offline ZIP extract a fresh copy instead. Use uv or a full Python with venv and pip if the local interpreter is incomplete. If both are missing, use the matching bootstrap script above. It checks the uv wheel digest before extraction and downloads a managed CPython 3.13 into the workspace. Reuse the same script for each command. Respect local execution policies. Do not change the user's global Python. The supported targets are x64 Windows and x86_64/arm64 Linux and macOS with compatible wheels.
5. For offline source setup, prepare wheels on a connected machine with the same OS, architecture and Python minor using `python -m pip download --only-binary=:all: --require-hashes -r sdk/requirements-studio.lock -d wheels`. Transfer the directory and set `VPP_WHEELHOUSE` to its absolute path before running `doctor`. The v1.0.0 Linux wheel archive only fits x86_64 Linux with Python 3.10. Offline uv also needs a cached interpreter. Never disable hash checks.
6. While runtime setup is blocked, `lookup`, `new-app`, `check`, default `pack-app` and `validate` work with CPython alone. Report missing simulation accurately. For a working checkout, proceed to `vpp-app-architect`.
