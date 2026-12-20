#!/usr/bin/env python3
"""Static pre-flight checker for VPP 1.0.0 applications (designed for Coding Agents)."""
from __future__ import annotations

import ast
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "packager"))

from privacy import is_private
from file_ops import is_link, is_reserved
from capability_rules import BY_ID  # noqa: E402
from package import Limits as PackageLimits, _OMIT_ROOTS  # noqa: E402


def _load_cap_meta() -> dict[str, dict]:
    path = REPO_ROOT / "catalog" / "capabilities.json"
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {c["id"]: c for c in data.get("capabilities", [])}


CAP_META: dict[str, dict] = _load_cap_meta()

# Map AST attribute chain suffixes on high-level readers/streams to capability IDs
MAX_HZ_ATTR_TO_CAP: dict[tuple[str, ...], str] = {
    ("battery", "watch"): "sensor.bms_state.v1",
    ("odometry", "watch"): "navigation.odometry.v1",
    ("motion", "state", "watch"): "motion.state.v1",
    ("remote", "state", "watch"): "remote.state.v1",
    ("location", "watch"): "location.geographic.v1",
    ("vision", "detections", "watch"): "perception.detections2d.v1",
    ("vision", "open_bev_map"): "perception.bev_map.v1",
    ("vision", "open_depth"): "perception.depth.v1",
}


def _attr_chain(node: ast.AST) -> tuple[str, ...]:
    parts: list[str] = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    parts.reverse()
    return tuple(parts)


def _literal_number(node: ast.AST) -> tuple[bool, Any]:
    if isinstance(node, ast.Constant):
        return True, node.value
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        ok, val = _literal_number(node.operand)
        if ok and type(val) in (int, float):
            return True, (-val if isinstance(node.op, ast.USub) else val)
    return False, None


def _check_static_max_hz(tree: ast.AST, rel_path: Path, errors: list[str]) -> None:
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        kw = next((k for k in node.keywords if k.arg == "max_hz"), None)
        if kw is None:
            continue
        ok, val = _literal_number(kw.value)
        if not ok or val is None:
            continue
        chain = _attr_chain(node.func)
        cap: str | None = None
        for suffix, cid in MAX_HZ_ATTR_TO_CAP.items():
            if len(chain) >= len(suffix) and chain[-len(suffix):] == suffix:
                cap = cid
                break
        if cap is None and len(chain) >= 2 and chain[-2:] in (("data", "subscribe"), ("streams", "open")):
            if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                cap = node.args[0].value
            else:
                cap_kw = next((k for k in node.keywords if k.arg == "capability"), None)
                if cap_kw and isinstance(cap_kw.value, ast.Constant) and isinstance(cap_kw.value.value, str):
                    cap = cap_kw.value.value
        if cap is None:
            continue

        if type(val) not in (int, float) or not math.isfinite(val) or val <= 0:
            errors.append(
                f"{rel_path}:{node.lineno}: invalid max_hz={val!r} for {cap} "
                f"(must be a positive finite number; runtime raises BAD_REQUEST)"
            )
            continue
        meta = CAP_META.get(cap)
        if not meta or meta.get("max_hz") is None:
            continue
        limit = meta["max_hz"]
        can_downsample = meta.get("supports_max_hz_downsample", meta.get("kind") == "state")
        if val > limit:
            errors.append(
                f"{rel_path}:{node.lineno}: max_hz={val} exceeds catalog limit {limit} Hz for {cap} "
                f"(runtime raises BAD_REQUEST instead of clamping)"
            )
        elif not can_downsample and val != limit:
            errors.append(
                f"{rel_path}:{node.lineno}: {cap} does not support max_hz downsampling "
                f"(omit max_hz or use {limit}; runtime raises BAD_REQUEST)"
            )

# Map common SDK call patterns to required capabilities for static leak detection
SDK_USAGE_RULES: list[tuple[str, str]] = [
    (r"\.speak\(", "tts.speak.v1"),
    (r"\.open_audio\(", "audio.session.v1"),
    (r"\.actions\.play\(", "robot.operations.v1"),
    (r"\.expression\.show\(", "robot.operations.v1"),
    (r"\.ear_light\.set\(", "robot.operations.v1"),
    (r"\.motion\.(stand|lie_down|head)\(", "robot.operations.v1"),
    (r"\.teleop\.session\(", "robot.teleop.v1"),
    (r"repeat_for_ms\s*=", "robot.operations.loop.v1"),
    (r"\.(watch_input|input_state)\(", "input.interrupt.v1"),
    (r"\.storage\.usb\.(snapshot|watch|list_files)\(", "storage.usb.read.v1"),
    (r"\.storage\.usb\.(read|iter_bytes)\(", "storage.usb.file_read.v1"),
    (r"\.audio\.play_file\(", "audio.file.v1"),
    (r"\.play_next_if_uninterrupted\(", "audio.file.continue.v1"),
    (r"\.audio\.set_file_volume\(", "audio.file.volume.v1"),
    (r"\.screen\.show_image\(", "display.image.v1"),
    (r"\.screen\.show_slideshow\(", "display.slideshow.v1"),
    (r"\bTransition\(", "display.transition.v1"),
    (r"\.video\.play_file\(", "video.file.v1"),
    (r"\.battery\.(get|watch)\(", "sensor.bms_state.v1"),
    (r"\.odometry\.(get|watch)\(", "navigation.odometry.v1"),
    (r"\.motion\.state\.(get|watch)\(", "motion.state.v1"),
    (r"\.remote\.state\.(get|watch)\(", "remote.state.v1"),
    (r"\.location\.(get|watch)\(", "location.geographic.v1"),
    (r"\.vision\.detections\.(get|watch)\(", "perception.detections2d.v1"),
    (r"\.vision\.poses\.events\(", "perception.poses.v1"),
    (r"\.vision\.open_bev_map\(", "perception.bev_map.v1"),
    (r"\.vision\.open_depth\(", "perception.depth.v1"),
    (r"\.input\.touch\.events\(", "input.touch.v1"),
    (r"\.input\.buttons\.events\(", "input.buttons.v1"),
    (r"\.speech\.events\(", "speech.events.v1"),
    (r"\.system\.motor_firmware\.get\(", "system.firmware_version.motor.v1"),
    (r"\.camera\.capture_jpeg\(", "camera.jpeg.v1"),
    (r"\.audio\.microphone\.open\(", "audio.microphone.v1"),
    (r"\.audio\.remote\.utterances\(", "audio.remote.utterances.v1"),
    (r"\.service_state\(", "services.http.state.v1"),
]


def _check_package_budget(
    app_dir: Path,
    limits: PackageLimits,
    errors: list[str],
    warnings: list[str],
    files: list[str] | None = None,
) -> dict[str, int]:
    """Pre-flight check against .vbot archive/payload/file/path limits."""
    total_bytes = 0
    file_count = 0
    for directory, dirs, names in os.walk(app_dir, followlinks=False):
        relative = Path(directory).relative_to(app_dir)
        if relative == Path("."):
            dirs[:] = sorted(d for d in dirs if d not in _OMIT_ROOTS)
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        found = set()
        for name in dirs + names:
            if is_private(name):
                errors.append(f"runtime/private file cannot be packaged: {(relative / name).as_posix()}")
            if name.casefold() in found:
                errors.append(f"case-insensitive filename collision: {relative / name}")
            found.add(name.casefold())
            if is_reserved(name):
                warnings.append(f"Windows reserved filename: {relative / name}")
        for name in dirs[:]:
            if is_link(Path(directory) / name):
                dirs.remove(name)
                errors.append(f"unsupported directory link: {relative / name}")
        for name in sorted(names):
            if name.endswith(".pyc"):
                continue
            full = Path(directory) / name
            rel_posix = (relative / name).as_posix()
            if rel_posix == "build/files.json":
                continue
            try:
                st = full.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            if files is not None:
                files.append(rel_posix)
            file_count += 1
            total_bytes += st.st_size
            if len(rel_posix) > limits.path_chars:
                errors.append(
                    f"path exceeds {limits.path_chars}-char .vbot limit ({len(rel_posix)} chars): {rel_posix}"
                )

    manifest_path = app_dir / "manifest.json"
    if manifest_path.is_file() and manifest_path.stat().st_size > limits.metadata_bytes:
        errors.append(
            f"manifest.json exceeds metadata limit of {limits.metadata_bytes // (1024 * 1024)} MiB"
        )

    if file_count + 1 > limits.files:
        errors.append(
            f"app contains {file_count} packageable files (+1 build/files.json), "
            f"exceeding the .vbot limit of {limits.files} files"
        )

    mib = 1024 * 1024
    archive_mib = limits.archive_bytes / mib
    payload_mib = limits.payload_bytes / mib
    unpacked_mib = total_bytes / mib
    if total_bytes > limits.payload_bytes:
        errors.append(
            f"app unpacked size ({unpacked_mib:.1f} MiB) exceeds the .vbot expanded payload limit "
            f"of {payload_mib:.0f} MiB (final compressed .vbot archive must also be <= {archive_mib:.0f} MiB)"
        )
    elif total_bytes > limits.archive_bytes:
        warnings.append(
            f"app unpacked size ({unpacked_mib:.1f} MiB) exceeds the {archive_mib:.0f} MiB .vbot archive limit; "
            f"packaging will fail unless compression reduces the final .vbot archive to <= {archive_mib:.0f} MiB"
        )

    return {
        "files": file_count,
        "unpacked_bytes": total_bytes,
        "archive_limit_bytes": limits.archive_bytes,
        "payload_limit_bytes": limits.payload_bytes,
        "file_limit": limits.files,
    }


def check_app(app_dir: Path, *, package_limits: PackageLimits | None = None, list_files: bool = False) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    app_dir = app_dir.resolve()
    manifest_path = app_dir / "manifest.json"
    if not manifest_path.is_file():
        return {"ok": False, "errors": ["manifest.json not found"], "warnings": []}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return {"ok": False, "errors": [f"invalid manifest.json: {exc}"], "warnings": []}

    files = [] if list_files else None
    package_stats = _check_package_budget(app_dir, package_limits or PackageLimits(), errors, warnings, files)

    compat = manifest.get("compatibility", {})
    req = set(compat.get("required_capabilities", []))
    opt = set(compat.get("optional_capabilities", []))
    declared = req | opt

    # Check unknown required capabilities and missing base dependencies
    for cap in sorted(req):
        if cap not in BY_ID:
            errors.append(f"unknown required capability: {cap}")
    for cap in sorted(declared):
        rule = BY_ID.get(cap)
        if rule:
            if rule.base and rule.base not in declared:
                errors.append(f"capability {cap} requires base capability {rule.base}")
            if rule.kind in ("state", "event", "query") and "device.data.v1" not in declared:
                errors.append(f"capability {cap} requires device.data.v1")
            if rule.kind in ("continuous_media", "bounded_result", "utterances") and "device.streams.v1" not in declared:
                errors.append(f"capability {cap} requires device.streams.v1")

    # Resource profile check for JPEG / H.265 / Depth / BEV
    res_profile = manifest.get("limits", {}).get("resource_profile")
    if res_profile == "device-state-small-v1" and (
        "camera.jpeg.v1" in declared
        or "perception.depth.v1" in declared
        or "perception.bev_map.v1" in declared
        or any(".video.h265" in c for c in declared)
    ):
        warnings.append("camera.jpeg.v1 / H.265 / BEV / depth streams recommend limits.resource_profile='perception-small-v1'")

    # Public LAN HTTP naming & relative-path convention checks
    services = manifest.get("services") or {}
    http_services = [
        name for name, cfg in services.items()
        if isinstance(cfg, dict) and cfg.get("protocol") == "http" and cfg.get("exposure") == "lan"
    ]
    for svc_name in http_services:
        if svc_name != "web":
            warnings.append(
                f"public LAN HTTP service '{svc_name}' is recommended to be named 'web' "
                f"(so external URLs uniformly use /apps/<app_id>/web/)"
            )

    # Check Python syntax, static SDK capability usage, and frontend root-absolute HTTP paths
    abs_frontend_re = re.compile(
        r"""(?:(?:fetch|EventSource)\(\s*|(?:\b(?:href|src|action)\s*=\s*))["']/(?:api|assets)/"""
    )
    device_dir = app_dir / "device"
    if device_dir.is_dir():
        inventory = json.loads((REPO_ROOT / "catalog/runtime-packages.json").read_text(encoding="utf-8"))
        known = {entry["name"].lower().replace("-", "_") for entry in inventory["packages"]}
        known.update({"vbot_app_sdk", "jwt", "dotenv", "multipart", "rpds", "attr"})
        known.update(path.stem for path in device_dir.iterdir())
        unavailable = {"winreg", "msvcrt", "winsound", "win32api", "tomllib", "wsgiref.types"}
        for py_file in sorted(device_dir.rglob("*.py")):
            src = py_file.read_text(encoding="utf-8")
            try:
                tree = ast.parse(src, filename=str(py_file), feature_version=(3, 10))
                compile(tree, str(py_file), "exec", dont_inherit=True)
            except SyntaxError as exc:
                errors.append(f"Python 3.10 syntax error in {py_file.relative_to(app_dir)}: {exc}")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and not node.level and node.module:
                    modules = [node.module]
                else:
                    continue
                for module in modules:
                    key = module.split(".")[0]
                    if key not in known and (module in unavailable or key not in sys.stdlib_module_names):
                        warnings.append(f"{py_file.relative_to(app_dir)}:{node.lineno}: verify '{module}' "
                                        "is available on the Python 3.10 robot runtime")
            _check_static_max_hz(tree, py_file.relative_to(app_dir), errors)
            for pattern, cap in SDK_USAGE_RULES:
                if re.search(pattern, src) and cap not in declared:
                    errors.append(
                        f"{py_file.relative_to(app_dir)} appears to use {cap} (matched `{pattern}`), "
                        f"but {cap} is not declared in manifest.json"
                    )
            if http_services:
                for lineno, line in enumerate(src.splitlines(), 1):
                    if abs_frontend_re.search(line):
                        errors.append(
                            f"{py_file.relative_to(app_dir)}:{lineno}: hardcoded root-absolute frontend URL "
                            f"('/api/...' or '/assets/...') breaks behind /apps/<app_id>/web/; "
                            f"use relative './api/...' or './assets/...' instead"
                        )
        if http_services:
            for web_file in sorted(device_dir.rglob("*")):
                if not web_file.is_file() or web_file.suffix.lower() not in (".html", ".htm", ".js", ".mjs", ".css"):
                    continue
                try:
                    content = web_file.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    continue
                for lineno, line in enumerate(content.splitlines(), 1):
                    if abs_frontend_re.search(line):
                        errors.append(
                            f"{web_file.relative_to(app_dir)}:{lineno}: hardcoded root-absolute frontend URL "
                            f"('/api/...' or '/assets/...') breaks behind /apps/<app_id>/web/; "
                            f"use relative './api/...' or './assets/...' instead"
                        )

    # Check Skill frontmatter & MCP contract
    agent = manifest.get("components", {}).get("agent")
    if isinstance(agent, dict):
        for skill in agent.get("skills", []):
            skill_md = app_dir / skill / "SKILL.md"
            if not skill_md.is_file():
                errors.append(f"missing {skill}/SKILL.md")
            else:
                text = skill_md.read_text(encoding="utf-8")
                parts = text.split("---", 2)
                if len(parts) != 3 or parts[0].strip():
                    errors.append(f"{skill}/SKILL.md missing YAML frontmatter")
                else:
                    m = re.search(r"(?m)^name:\s*([a-z][a-z0-9-]*)\s*$", parts[1])
                    if not m or m.group(1) != Path(skill).name:
                        errors.append(f"{skill}/SKILL.md frontmatter name must match folder name '{Path(skill).name}'")
        mcp = agent.get("internal_mcp")
        if isinstance(mcp, dict):
            contract_path = app_dir / mcp.get("contract", "")
            if not contract_path.is_file():
                errors.append(f"missing MCP contract file: {mcp.get('contract')}")

    return {
        "ok": len(errors) == 0,
        "app_dir": str(app_dir),
        "package_stats": package_stats,
        **({"package_files": sorted([*files, "build/files.json"])} if files is not None else {}),
        "errors": errors,
        "warnings": warnings,
    }


def main() -> int:
    if len(sys.argv) != 2:
        print("Usage: app_checker.py <app_dir>", file=sys.stderr)
        return 2
    res = check_app(Path(sys.argv[1]))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
