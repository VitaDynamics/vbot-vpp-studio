# 第三方组件

调试台的 `simulator/web_preview/babo.mesh` 由 VitaDynamics 的 VBOT Lab 四足版 VbotBaboEDU 关节描述和 STL 模型简化、量化得到。源版本为 `d33c2fe4f39d46a1b498223bb300a979824e3de3` 的 `assets/robots/foot_quadruped/`。转换脚本见 `tools/build_preview_model.py`。模型沿用 [Apache-2.0](LICENSE)，保留[原始署名](simulator/web_preview/NOTICE)。

Windows x64 离线包的 CPython 3.13.17 许可证位于 `runtime/python/LICENSE.txt`。锁定依赖见 `sdk/requirements-win-amd64.lock`，含 pywin32 312 和 tzdata 2026.6，许可文件随依赖保留。来自 conda-forge 的 libFLAC 1.5.0、libogg 1.3.5、Zstandard 1.5.7 及许可文件位于 `runtime/native/`。

开发依赖以原始 wheel 形式提供。许可证、署名与 NOTICE 保留在各 wheel 中的 .dist-info/ 或 licenses/ 等原有目录。安装后可在虚拟环境 site-packages 中查看。

| 组件 | 版本 | wheel 内许可证/通知文件数 |
| --- | --- | --- |
| annotated-types | 0.8.0 | 1 |
| anyio | 4.16.0 | 1 |
| attrs | 26.1.0 | 1 |
| certifi | 2026.10.23 | 1 |
| cffi | 2.1.1 | 2 |
| click | 8.5.0 | 1 |
| cryptography | 50.0.2 | 4 |
| exceptiongroup | 1.3.1 | 1 |
| h11 | 0.16.0 | 1 |
| httpcore | 1.0.9 | 1 |
| httpx | 0.28.1 | 1 |
| httpx-sse | 0.4.3 | 1 |
| idna | 3.20 | 1 |
| jsonschema | 4.26.0 | 1 |
| jsonschema-specifications | 2025.9.1 | 1 |
| mcp | 1.30.0 | 1 |
| pycparser | 3.11 | 1 |
| pydantic | 2.14.3 | 1 |
| pydantic_core | 2.50.4 | 1 |
| pydantic-settings | 2.15.0 | 1 |
| PyJWT | 2.15.1 | 2 |
| python-dotenv | 1.2.4 | 1 |
| python-multipart | 0.0.32 | 1 |
| referencing | 0.37.0 | 1 |
| rpds-py | 0.30.0 | 1 |
| sse-starlette | 3.5.1 | 2 |
| starlette | 1.7.0 | 1 |
| typing_extensions | 4.16.0 | 1 |
| typing-inspection | 0.4.5 | 1 |
| uvicorn | 0.54.0 | 1 |
