# VPP Python SDK 与离线依赖包（`v1.0.0`）

<p align="center"><a href="README.md">English</a> | 中文</p>

Windows、Linux、macOS 源码工作区先运行 `python vpp.py doctor`，自动按 [requirements-studio.lock](requirements-studio.lock) 安装开发机依赖，直接使用仓库中的 SDK。详见[环境准备](../skills/vpp-workspace-setup/SKILL.md)。`requirements-win-amd64.lock` 用于构建 [Windows x64 离线包](../docs/windows.zh-CN.md)。设备仍使用 Python 3.10。

本目录包含：
- `python/vbot_app_sdk/`：VPP 1.0.0 完整 Python SDK 源码（`vbot_app_sdk 1.0.0`，供开发者阅读、IDE 跳转与 Coding Agent 检索；支持的机器人系统软件版本见[版本兼容矩阵](../docs/compatibility.zh-CN.md)）。
- `requirements-dev.lock`：与设备运行环境完全一致的 30 个 Python 3.10 依赖哈希锁定文件。

二进制分发包（`vbot_app_sdk-1.0.0-py3-none-any.whl` 与 `vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz`）通过 **GitHub Releases** 发布，并自动镜像同步至 **腾讯 CNB（中国大陆镜像）**，不纳入 Git 源码历史管理：

- GitHub Release：`https://github.com/VitaDynamics/vbot-vpp-studio/releases/tag/v1.0.0`
- 腾讯 CNB 国内镜像：`https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/tag/v1.0.0`

## 从 Release 下载并离线安装（Ubuntu 22.04 x86_64 / Python 3.10）

```bash
# 1a. 中国大陆用户推荐从腾讯 CNB 镜像下载
mkdir -p sdk/dist sdk/wheels
for f in vbot_app_sdk-1.0.0-py3-none-any.whl vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz SHA256SUMS.txt; do
  curl -fSL "https://cnb.cool/Vbot/vbot-vpp-studio/-/releases/download/v1.0.0/${f}" -o "sdk/dist/${f}"
done

# 1b. 或从 GitHub Release 下载
# gh release download v1.0.0 -R VitaDynamics/vbot-vpp-studio -D sdk/dist \
#   -p 'vbot_app_sdk-1.0.0-py3-none-any.whl' \
#   -p 'vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz' \
#   -p 'SHA256SUMS.txt'

# 2. 校验完整性并解压离线 wheels
(cd sdk/dist && sha256sum -c SHA256SUMS.txt)
tar -xzf sdk/dist/vpp-offline-wheels-1.0.0-py310-linux-x86_64.tar.gz -C sdk/wheels

# 3. 创建 Python 3.10 虚拟环境并纯离线安装
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install --no-index --find-links ./sdk/wheels --require-hashes -r ./sdk/requirements-dev.lock
python -m pip install --no-index --no-deps ./sdk/dist/vbot_app_sdk-1.0.0-py3-none-any.whl
```
