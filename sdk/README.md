# VPP Python SDK & Offline Dependencies (`v1.0.0`)

<p align="center">English | <a href="README.zh-CN.md">中文</a></p>

On Windows, Linux and macOS, run `python vpp.py doctor` from the source root. It installs [requirements-studio.lock](requirements-studio.lock) and uses the SDK in this tree. See [setup](../skills/vpp-workspace-setup/SKILL.md). The [Windows offline bundle](../docs/windows.md) uses `requirements-win-amd64.lock`. Device code still targets Python 3.10.

This directory contains:
- `python/vbot_app_sdk/`: Complete VPP 1.0.0 Python SDK source (`vbot_app_sdk 1.0.0`, for developer reading, IDE navigation, and Coding Agent inspection; see [Compatibility Matrix](../docs/compatibility.md) for supported robot system versions).
- `requirements-dev.lock`: Hash-locked file listing all 30 Python 3.10 runtime packages matching the robot runtime.

Binary distribution bundles (`vbot_app_sdk-1.0.0-py3-none-any.whl` and `vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz`) are published via **GitHub Releases** and automatically mirrored to **Tencent CNB (Mainland China)**:

- GitHub Release: `https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0`
- Tencent CNB Mirror (Mainland China): `https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0`

## Download from Release & Install Offline (Ubuntu 22.04 x86_64 / Python 3.10)

```bash
# 1a. Download from GitHub Release (international)
mkdir -p sdk/dist sdk/wheels
gh release download v1.0.0 -R VitaDynamics/vbot-vpp-studio -D sdk/dist \
  -p 'vbot_app_sdk-1.0.0-py3-none-any.whl' \
  -p 'vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz' \
  -p 'SHA256SUMS.txt'

# 1b. Or download from Tencent CNB Mirror (Mainland China, no proxy required)
# for f in vbot_app_sdk-1.0.0-py3-none-any.whl vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz SHA256SUMS.txt; do
#   curl -fSL "https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.0.0/${f}" -o "sdk/dist/${f}"
# done

# 2. Verify SHA-256 checksums and extract offline wheels
(cd sdk/dist && sha256sum -c SHA256SUMS.txt)
tar -xzf sdk/dist/vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz -C sdk/wheels

# 3. Create a Python 3.10 virtualenv and install completely offline
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links ./sdk/wheels --require-hashes -r ./sdk/requirements-dev.lock
python -m pip install --no-index --no-deps ./sdk/dist/vbot_app_sdk-1.0.0-py3-none-any.whl
```
