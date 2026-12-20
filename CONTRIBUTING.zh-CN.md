# 贡献指南与能力文档维护规范

<p align="center"><a href="CONTRIBUTING.md">English</a> | 中文</p>

本文档沉淀了 `vbot-vpp-studio` 新增或变更 VPP 能力时的统一规范。后续每次合入新能力、SDK 接口或行为约束时，请严格按以下 **8 层同步清单** 与 **Agent 高 Token 利用率原则** 补充，确保人类开发者、静态检查器、本地仿真器与 Coding Agent 始终保持一致。

---

## 1. 新增 / 变更能力的 8 层同步清单

| 序号 | 维护层级 | 涉及文件 | 必做要求 |
| --- | --- | --- | --- |
| 1 | **SDK 源码** | `sdk/python/vbot_app_sdk/` | 补充强类型方法与冻结数据模型；在 SDK 层做基础入参防呆（如 `max_hz` 须为正有限数、表情仅接受预设名称字符串）；严禁透出未公开的内部数字 ID。 |
| 2 | **打包规则与静态检查** | `tools/packager/capability_rules.py`、`tools/checkers/app_checker.py` | 登记 `Rule`（`id`、`kind`、`base`、`rate`、`burst`）；在 `SDK_USAGE_RULES` 中补齐静态能力漏配正则，高带宽能力加入 `limits.resource_profile` 提醒，含 `max_hz` 的接口加入 `MAX_HZ_ATTR_TO_CAP` 静态越界扫描。 |
| 3 | **机器可读事实源** | `catalog/capabilities.json`、`catalog/sdk-api-index.json`、`catalog/error-codes.json`（如有预设变更含 `catalog/actions.json`） | `catalog/capabilities.json` 必须与 `capability_rules.py` 1:1 对齐，每项**必填** `id`、`kind`、`requires`、`sdk_entry`、`recipe`、`guide_section`；所有数据/流能力**必填** `rate_bytes_per_sec`、`burst_bytes`、`max_hz`、`supports_max_hz_downsample`。 |
| 4 | **Agent 单次查询工具** | `tools/cli/vpp_lookup.py` | 在 `TOPIC_ALIASES`、`CAP_TO_API` 与 `list_topics_markdown()` 中补充关键词、最小化 API 切片与章节索引，保证 `python3 tools/cli/vpp_dev.py lookup <关键词>` 单次调用即可拿到完整上下文。 |
| 5 | **本地协议仿真器** | `simulator/mock_runtime/state.py`、`simulator/mock_runtime/host.py` | 在 `state.py` 提供贴近真机的合成默认数据与注入辅助方法；在 `host.py` 对齐真机的权限门禁、`max_hz` 超限直接报 `BAD_REQUEST`（禁止静默截断）及可空字段/降级场景。 |
| 6 | **可运行配方（Recipe）** | `recipes/<NN>-<slug>/recipe.py`、`README.md`、`README.zh-CN.md`、`recipes/README*.md` | 编写最小、独立、被单元测试覆盖的 `recipe.py`（含正常路径、资源释放与降级处理），配齐中英文 `README`，并登记到 `recipes/README.md` 与 `recipes/README.zh-CN.md`。 |
| 7 | **开发指南与 Agent 入口** | `docs/guides/vpp-sdk-developer-guide.md`、`docs/compatibility*.md`、`AGENTS*.md`、`skills/` | 同步更新开发指南目录锚点、1.1 全景表、2.4 能力总表（含 `max_hz`）、2.5 资源档位、对应 `3.X` 章节（参数/字段表、坐标系/零值/降级语义、错误码、可运行 Python 示例）以及第 6 节边界附录；`AGENTS*.md` 与 `skills/` 仅放跨能力的精炼规则，保持低 Token 体积。 |
| 8 | **回归测试与发布同步** | `tests/mock_runtime_full_test.py`、`tests/templates_and_runner_test.py` | 覆盖未声明能力拦截、正常流转、越界/异常（如 `max_hz` 超限、标定缺失降级）、静态检查器拦截、`vpp_dev.py lookup` 查询及 Recipe 端到端执行。 |

---

## 2. 文档与 Agent Token 友好设计原则

1. **优先单次精准查询（禁止通读巨型文档）**：
   - 任何新能力都必须通过以下两条命令一跳直达，无需 Agent 在多个文件之间反复检索或通读数千行指南：
     ```bash
     python3 tools/cli/vpp_dev.py lookup --list
     python3 tools/cli/vpp_dev.py lookup <关键词或能力ID...>
     ```
   - 保持配方精炼、`CAP_TO_API` 切片精准，使单个能力域的 `lookup` 输出控制在 **2,000 tokens 以内**（不含 `--with-guide`）。
2. **错误左移到开发阶段**：
   - 所有硬性边界（`max_hz` 上限、字节/时长/频率限制、坐标系、零值含义、可空字段降级）必须在文档中明示“超限报错（`BAD_REQUEST` / `RATE_LIMITED`）还是自动降级”，禁止含糊表述。
   - 能静态检查的规则同步写入 `app_checker.py`，运行时规则同步写入 `simulator/mock_runtime`，把问题消灭在真机部署之前。
3. **中英双语严格成对**：
   - 仓库内每个含 `README.md` 的目录都必须成对提供 `README.zh-CN.md`（由 `test_all_readmes_are_bilingual_paired` 自动校验）；顶层规范文件（`AGENTS.md`、`CHANGELOG.md`、`CONTRIBUTING.md`、`docs/compatibility.md`）保持中英双语成对维护。
4. **开源仓库脱敏红线**：
   - 严禁写入内部代号、内部链接/地址、私网 IP、个人邮箱/路径、凭据、宿主内部实现细节或未公开的内部数字 ID。
   - 严禁将二进制 `.whl` 提交入 Git（`sdk/dist/` 与 `sdk/wheels/` 保持在 `.gitignore` 中，统一通过 Releases 分发）。

---

## 3. 提交前与发版验收清单

每次补充新能力或更新文档后，提交前必须完成以下检查：

```bash
# 1. 运行全量测试套件（仿真器、模板、打包器、静态检查器、lookup 路由）
python3 tools/cli/vpp_dev.py test

# 2. 验证单命令查询索引与新能力输出
python3 tools/cli/vpp_dev.py lookup --list
python3 tools/cli/vpp_dev.py lookup <新能力关键词>
```

同时核验：
- `docs/guides/vpp-sdk-developer-guide.md` 中所有 Python 与 JSON 代码块语法解析无误；
- 全仓所有 Markdown 相对路径链接无断链；
- **若修改了 `sdk/python/vbot_app_sdk/*.py`**：重新构建符合 PEP 427 的 `vbot_app_sdk-<ver>-py3-none-any.whl` 并重新生成 `SHA256SUMS.txt`，上传至对应 GitHub Release，触发 `.github/workflows/sync-to-cnb.yml` 同步至腾讯 CNB 镜像，并在干净的 Python 3.10 虚拟环境中完成离线安装与全量测试（`sha256sum -c SHA256SUMS.txt` → 离线 `pip install` → `vpp_dev.py doctor` → `vpp_dev.py test` 全部通过且 0 跳过）。

## Windows x64

构建 Windows x64 离线包时，在干净的已提交源码检出目录中执行以下命令。构建需要网络和 Python 3.11，发行包在用户端离线运行。CI 会在 Windows 解压后复测，并在 Linux 上校验生成的应用。

```bash
python -m pip install ziglang==0.14.1 zstandard==0.26.0
python tools/windows/build.py --commit HEAD --cache ../studio-downloads
python -m pip wheel --no-deps --wheel-dir dist ./sdk
```

发行脚本从指定提交读取源码、依赖锁和启动器，忽略暂存区与工作区修改。发布前检查 ZIP 文件列表和源码摘要，发现私有文件或额外源码时终止。请只分发经审核的产物，勿上传整个 dist 目录。
