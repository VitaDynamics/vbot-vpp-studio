# Contributing & Capability Documentation Standard

<p align="center">English | <a href="CONTRIBUTING.zh-CN.md">中文</a></p>

This document defines the maintenance and documentation standard for `vbot-vpp-studio`. Whenever a new VPP capability, SDK API, or behavior change is introduced, follow this 8-layer checklist so human developers, static checkers, the local simulator, and Coding Agents stay 100% synchronized.

---

## 1. Eight-Layer Checklist for Adding or Updating a Capability

| # | Layer | Files to Update | Mandatory Requirements |
| --- | --- | --- | --- |
| 1 | **SDK Source** | `sdk/python/vbot_app_sdk/` | Add typed methods & frozen dataclass/frame models; validate basic argument invariants locally (e.g., positive finite `max_hz`, preset-name-only expression strings); never expose internal numeric IDs. |
| 2 | **Packager & Static Checker** | `tools/packager/capability_rules.py`, `tools/checkers/app_checker.py` | Register `Rule` (`id`, `kind`, `base`, `rate`, `burst`); add static leak rule in `SDK_USAGE_RULES`, `limits.resource_profile` recommendation if high-bandwidth, and `MAX_HZ_ATTR_TO_CAP` entry if `max_hz` applies. |
| 3 | **Machine-Readable Catalogs** | `catalog/capabilities.json`, `catalog/sdk-api-index.json`, `catalog/error-codes.json` *(and `catalog/actions.json` if presets change)* | Keep `catalog/capabilities.json` strictly 1:1 with `capability_rules.py`. Every capability **must** declare `id`, `kind`, `requires`, `sdk_entry`, `recipe`, and `guide_section`; every data/stream capability **must** declare `rate_bytes_per_sec`, `burst_bytes`, `max_hz`, and `supports_max_hz_downsample`. |
| 4 | **Single-Call Agent Lookup** | `tools/cli/vpp_lookup.py` | Register domain keywords in `TOPIC_ALIASES`, SDK symbol slices in `CAP_TO_API`, and section keywords in `list_topics_markdown()` so `python3 tools/cli/vpp_dev.py lookup <topic>` works in a single low-token call. |
| 5 | **Local Protocol Simulator** | `simulator/mock_runtime/state.py`, `simulator/mock_runtime/host.py` | Provide realistic synthetic default payloads and injection helpers (`state.py`); enforce exact capability prerequisites, `max_hz` upper-bound `BAD_REQUEST` (never silently clamp), and nullable/degradation paths (`host.py`). |
| 6 | **Runnable Recipe** | `recipes/<NN>-<slug>/recipe.py`, `README.md`, `README.zh-CN.md`, `recipes/README*.md` | Add a minimal, self-contained, test-verified `recipe.py` demonstrating happy path + safe cleanup/degradation, paired with bilingual EN/ZH READMEs and indexed in `recipes/README.md` & `recipes/README.zh-CN.md`. |
| 7 | **Developer Guide & Agent Rules** | `docs/guides/vpp-sdk-developer-guide.md`, `docs/compatibility*.md`, `AGENTS*.md`, `skills/` | Update the developer guide TOC, Section 1.1 overview, Section 2.4 capability table (including `max_hz`), Section 2.5 resource profile, the target Section `3.X` (exact signatures, coordinate/unit/zero-value semantics, failure codes, runnable Python snippet), and Section 6 boundary appendix. Keep `AGENTS.md` and `skills/` concise—add only cross-cutting rules. |
| 8 | **Tests & Release Sync** | `tests/mock_runtime_full_test.py`, `tests/templates_and_runner_test.py` | Cover capability gating, happy path, out-of-range/error cases (e.g., `max_hz` overflow, nullable degradation), static checker rules, `vpp_dev.py lookup`, and recipe execution. |

---

## 2. Documentation Design Principles (Agent Token-Efficiency)

1. **One-Call Lookup First**: Coding Agents should never have to read the full multi-thousand-line developer guide or full API index wholesale. Every capability must be discoverable via:
   ```bash
   python3 tools/cli/vpp_dev.py lookup --list
   python3 tools/cli/vpp_dev.py lookup <topic_or_capability...>
   ```
   Keep individual domain `lookup` responses compact (typically **< 2,000 tokens** without `--with-guide`) by keeping recipes concise and `CAP_TO_API` mappings narrowly scoped.
2. **Shift-Left Error Prevention**: Document exact hard bounds (`max_hz`, byte/duration limits, rate limits, coordinate frames, zero-value semantics, nullable fields) and state explicitly whether violations raise `BAD_REQUEST` / `RATE_LIMITED` vs. degrade. Mirror those same checks in `app_checker.py` (static) and `simulator/mock_runtime` (simulation) so bugs are caught before touching a physical robot.
3. **Strict Bilingual Parity**: Every directory containing `README.md` must have a paired `README.zh-CN.md` (enforced by `test_all_readmes_are_bilingual_paired`). Top-level guides (`AGENTS.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/compatibility.md`) maintain EN/ZH pairs.
4. **Public Repository Hygiene**:
   - Keep the repository 100% free of internal codenames, private links/URLs, internal host implementation details, credentials, private IPs, or unexposed internal numeric IDs.
   - Keep binary `.whl` files out of Git (`sdk/dist/` and `sdk/wheels/` stay in `.gitignore`).

---

## 3. Pre-Push & Release Verification Checklist

Run before pushing any capability or documentation update:

```bash
# 1. Full unit & simulator test suite
python3 tools/cli/vpp_dev.py test

# 2. Verify lookup index & new topic output
python3 tools/cli/vpp_dev.py lookup --list
python3 tools/cli/vpp_dev.py lookup <new_topic>
```

Also verify:
- Every Python and JSON fenced code block in `docs/guides/vpp-sdk-developer-guide.md` parses without syntax errors.
- Zero broken relative Markdown links across all `.md` files.
- **When `sdk/python/vbot_app_sdk/*.py` changes**: rebuild `vbot_app_sdk-<ver>-py3-none-any.whl` (PEP 427 compliant with `RECORD`) and `SHA256SUMS.txt`, upload to the target GitHub Release, trigger `.github/workflows/sync-to-cnb.yml` to mirror Git + Release assets to Tencent CNB, and verify clean offline Python 3.10 venv installation (`sha256sum -c SHA256SUMS.txt` -> offline `pip install` -> `vpp_dev.py doctor` -> `vpp_dev.py test` with 0 skipped tests).

## Windows x64

To build the Windows x64 bundle, run the following in a clean committed checkout using Python 3.11 and network access. The result works offline. CI exercises the extracted ZIP on Windows and validates its app on Linux.

```bash
python -m pip install ziglang==0.14.1 zstandard==0.26.0
python tools/windows/build.py --commit HEAD --cache ../studio-downloads
python -m pip wheel --no-deps --wheel-dir dist ./sdk
```

The release builder reads source, dependency pins and launcher code from the selected commit. It ignores staged and unstaged edits and checks ZIP paths and source digests before publication. Distribute only reviewed artifacts. Keep the rest of dist local.
