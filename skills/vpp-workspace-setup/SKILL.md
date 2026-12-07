---
name: vpp-workspace-setup
description: Inspect the developer workstation for VPP 1.0.0 development, check Python 3.10 and optional runtime dependencies (mcp, starlette, uvicorn, httpx, jsonschema), and guide offline or venv setup without connecting to a robot.
---

# VPP Workspace Setup

1. Run read-only inventory:
   ```bash
   python3 tools/cli/vpp_dev.py doctor
   ```
2. Interpret the output:
   - `tools/packager` (`pack-app` / `validate`) and `tools/checkers` (`check`) require **Python 3.10+ stdlib only**.
   - Running MCP / LAN HTTP apps inside `simulator/mock_runtime` requires the packages listed in `sdk/requirements-dev.lock` (`mcp==1.30.0`, `starlette`, `uvicorn`, `httpx`, `jsonschema`).
3. If runtime packages or `vbot_app_sdk` are missing and the user asks to install them:
   - Offline mode (recommended — download binary wheels from Release `v1.0.0` via GitHub or Tencent CNB mirror into `sdk/dist/` and `sdk/wheels/`, Linux x86_64 / Python 3.10):
     ```bash
     mkdir -p sdk/dist sdk/wheels
     gh release download v1.0.0 -R VitaDynamics/vbot-vpp-studio -D sdk/dist \
       -p 'vbot_app_sdk-1.0.0-py3-none-any.whl' \
       -p 'vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz' \
       -p 'SHA256SUMS.txt'
     # Mainland China mirror alternative:
     # for f in vbot_app_sdk-1.0.0-py3-none-any.whl vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz SHA256SUMS.txt; do
     #   curl -fSL "https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.0.0/${f}" -o "sdk/dist/${f}"
     # done
     (cd sdk/dist && sha256sum -c SHA256SUMS.txt)
     tar -xzf sdk/dist/vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz -C sdk/wheels

     python3.10 -m venv .venv
     source .venv/bin/activate
     python -m pip install --no-index --find-links ./sdk/wheels --require-hashes -r ./sdk/requirements-dev.lock
     python -m pip install --no-index --no-deps ./sdk/dist/vbot_app_sdk-1.0.0-py3-none-any.whl
     ```
   - Online dev mode (non-x86_64 or macOS/other platforms):
     ```bash
     python3.10 -m pip install -r ./sdk/requirements-dev.lock
     # Also install vbot_app_sdk-1.0.0-py3-none-any.whl from Release v1.0.0 (or use tools/cli/vpp_dev.py which injects sdk/python automatically)
     ```
4. Verify the repository test suite passes:
   ```bash
   python3 tools/cli/vpp_dev.py test
   ```
