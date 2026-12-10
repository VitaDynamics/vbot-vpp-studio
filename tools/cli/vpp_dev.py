#!/usr/bin/env python3
"""Unified developer CLI for VBOT VPP Studio (doctor / lookup / new-app / check / sim / test-app / pack-app / validate / test)."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools" / "packager"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "checkers"))
sys.path.insert(0, str(REPO_ROOT / "sdk" / "python"))

from app_checker import check_app  # noqa: E402
from package import PackageError, pack, validate  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from vpp_lookup import format_lookup_markdown, list_topics_markdown, lookup  # noqa: E402

IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
TEMPLATES = ("agent-mcp-app", "device-web-app", "skill-only-app", "vpu-codec-app")


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def cmd_doctor(_args) -> int:
    info = {
        "ok": True,
        "python": sys.version.split()[0],
        "repo_root": str(REPO_ROOT),
        "sdk_bundled": (REPO_ROOT / "sdk" / "python" / "vbot_app_sdk" / "runtime.py").is_file(),
        "mcp_version": _pkg_version("mcp"),
        "starlette_version": _pkg_version("starlette"),
        "uvicorn_version": _pkg_version("uvicorn"),
        "httpx_version": _pkg_version("httpx"),
        "jsonschema_version": _pkg_version("jsonschema"),
        "templates": list(TEMPLATES),
    }
    missing = [k for k in ("mcp_version", "starlette_version", "uvicorn_version", "httpx_version", "jsonschema_version") if not info[k]]
    if missing:
        info["note"] = (
            "Optional runtime packages not installed in current Python environment: "
            + ", ".join(missing)
            + ". Pack/validate works with stdlib only; install sdk/requirements-dev.lock to run MCP/Web apps locally."
        )
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_new_app(args) -> int:
    app_id = args.app_id
    if not IDENTIFIER.fullmatch(app_id):
        print(json.dumps({"ok": False, "message": "app_id must match ^[a-z][a-z0-9_-]{0,47}$"}), file=sys.stderr)
        return 1
    template_dir = REPO_ROOT / "templates" / args.template
    target = Path(args.output).resolve() if args.output else (REPO_ROOT / "apps" / app_id)
    if target.exists():
        print(json.dumps({"ok": False, "message": f"output directory already exists: {target}"}), file=sys.stderr)
        return 1
    shutil.copytree(template_dir, target)

    old_id = args.template
    old_skill = old_id.replace("_", "-")
    new_skill = app_id.replace("_", "-")
    old_skill_dir = target / "agent" / "skills" / old_skill
    new_skill_dir = target / "agent" / "skills" / new_skill
    if old_skill_dir.exists() and old_skill_dir != new_skill_dir:
        old_skill_dir.rename(new_skill_dir)

    for path in sorted(target.rglob("*")):
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        text = text.replace(f"agent/skills/{old_skill}", f"agent/skills/{new_skill}")
        text = text.replace(f"name: {old_skill}", f"name: {new_skill}")
        text = text.replace(f'"{old_id}"', f'"{app_id}"')
        text = text.replace(f"{old_id}-mcp", f"{app_id}-mcp")
        path.write_text(text, encoding="utf-8")

    print(json.dumps({"ok": True, "app_id": app_id, "template": args.template, "output": str(target)}, ensure_ascii=False, indent=2))
    return 0


def _resolve_input_path(raw: str) -> str:
    path = Path(raw)
    if path.is_absolute():
        return str(path)
    if path.exists():
        return str(path.resolve())
    in_repo = REPO_ROOT / path
    if in_repo.exists():
        return str(in_repo.resolve())
    return str(path.resolve())


def cmd_check(args) -> int:
    res = check_app(Path(_resolve_input_path(args.source)))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def cmd_sim(args) -> int:
    cmd = [sys.executable, "-m", "simulator.mock_runtime", _resolve_input_path(args.source)]
    if args.usb_dir:
        cmd += ["--usb-dir", _resolve_input_path(args.usb_dir)]
    if args.call:
        cmd += ["--call", args.call, "--arguments", args.arguments]
    if args.duration:
        cmd += ["--duration", str(args.duration)]
    if args.offline:
        cmd.append("--offline")
    if args.no_enforce_caps:
        cmd.append("--no-enforce-caps")
    if args.ui:
        cmd.append("--ui")
    if args.ui_port:
        cmd += ["--ui-port", str(args.ui_port)]
    if args.gateway_port:
        cmd += ["--gateway-port", str(args.gateway_port)]
    if args.stream_hz:
        cmd += ["--stream-hz", str(args.stream_hz)]
    if args.scenario:
        cmd += ["--scenario", _resolve_input_path(args.scenario)]
    if args.report:
        report_path = Path(args.report).resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        cmd += ["--report", str(report_path)]
    return subprocess.run(cmd, cwd=str(REPO_ROOT)).returncode


def cmd_test_app(args) -> int:
    app_dir = Path(_resolve_input_path(args.source))
    if not app_dir.is_dir():
        print(json.dumps({"ok": False, "message": f"app directory not found: {app_dir}"}, ensure_ascii=False), file=sys.stderr)
        return 1
    tests_dir = app_dir / "tests"
    if not tests_dir.is_dir():
        if args.allow_empty:
            print(json.dumps({"ok": True, "app_dir": str(app_dir), "skipped": True, "reason": "no tests/ directory"}, ensure_ascii=False, indent=2))
            return 0
        print(json.dumps({"ok": False, "message": f"tests/ directory not found in {app_dir}"}, ensure_ascii=False), file=sys.stderr)
        return 1

    env = os.environ.copy()
    py_paths = [str(REPO_ROOT), str(REPO_ROOT / "sdk" / "python")]
    if (app_dir / "device").is_dir():
        py_paths.append(str(app_dir / "device"))
    existing = env.get("PYTHONPATH")
    if existing:
        py_paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    env["VPP_STUDIO_ROOT"] = str(REPO_ROOT)

    cmd = [
        sys.executable, "-m", "unittest", "discover",
        "-s", str(tests_dir),
        "-p", args.pattern,
        "-v",
    ]
    return subprocess.run(cmd, cwd=str(app_dir), env=env).returncode


def cmd_pack_app(args) -> int:
    try:
        codecs = json.loads(Path(args.resource_codecs).read_text(encoding="utf-8")) if args.resource_codecs else None
        inputs = json.loads(Path(args.resource_inputs).read_text(encoding="utf-8")) if args.resource_inputs else None
        output = Path(args.output)
        if output.exists():
            output.unlink()
        result = asdict(pack(
            Path(_resolve_input_path(args.source)),
            output,
            resource_compression=args.resource_compression,
            resource_codecs=codecs,
            resource_inputs=inputs,
        ))
        print(json.dumps({"ok": True, "output": str(output), "bytes": output.stat().st_size, "result": result}, ensure_ascii=False, indent=2))
        return 0
    except (PackageError, OSError, ValueError) as error:
        print(json.dumps({"ok": False, "message": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


def cmd_validate(args) -> int:
    try:
        result = asdict(validate(Path(args.package)))
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False, indent=2))
        return 0
    except (PackageError, OSError, ValueError) as error:
        print(json.dumps({"ok": False, "message": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1


def cmd_lookup(args) -> int:
    if args.list or not args.queries:
        print(list_topics_markdown())
        return 0
    res = lookup(args.queries, include_recipe=not args.no_recipe, include_guide=args.with_guide)
    if args.format == "json":
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(format_lookup_markdown(res))
    return 0 if (res["capabilities"] or res["extra_topics"]) else 1


def cmd_test(_args) -> int:
    return subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(REPO_ROOT / "tests"), "-p", "*_test.py", "-v"],
        cwd=str(REPO_ROOT),
    ).returncode


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Inspect Python environment, bundled SDK, and available templates")
    p_lkp = sub.add_parser("lookup", help="Token-efficient single-call lookup for capabilities, exact SDK signatures, limits, and runnable recipes")
    p_lkp.add_argument("queries", nargs="*", help="Capability IDs or topic keywords (e.g. bev depth ear_light teleop)")
    p_lkp.add_argument("--list", action="store_true", help="Print compact index of all topics, capabilities, max_hz, and recipes")
    p_lkp.add_argument("--format", choices=("md", "json"), default="md")
    p_lkp.add_argument("--no-recipe", action="store_true", help="Omit runnable recipe code for an even smaller response")
    p_lkp.add_argument("--with-guide", action="store_true", help="Inline only the matching developer guide section(s)")
    sub.add_parser("test", help="Run repository test suite (simulator, templates, packager, checkers)")

    p_new = sub.add_parser("new-app", help="Create a new VPP 1.0.0 app from a template")
    p_new.add_argument("app_id", help="Unique app_id matching ^[a-z][a-z0-9_-]{0,47}$")
    p_new.add_argument("--template", choices=TEMPLATES, default="agent-mcp-app")
    p_new.add_argument("--output", help="Target directory (default: apps/<app_id>)")

    p_chk = sub.add_parser("check", help="Run static capability, schema, and contract checks on an app")
    p_chk.add_argument("source", help="App source directory")

    p_sim = sub.add_parser("sim", help="Run an unmodified VPP app locally inside simulator/mock_runtime")
    p_sim.add_argument("source", help="App source directory")
    p_sim.add_argument("--usb-dir", help="Optional local folder mounted as a virtual read-only USB drive")
    p_sim.add_argument("--call", help="Optional MCP tool name to invoke once and exit")
    p_sim.add_argument("--arguments", default="{}", help="JSON arguments for --call")
    p_sim.add_argument("--duration", type=float, default=0.0, help="Run for N seconds then exit")
    p_sim.add_argument("--offline", action="store_true", help="Simulate network.internet.v1 effective=false")
    p_sim.add_argument("--no-enforce-caps", action="store_true", help="Disable strict capability enforcement")
    p_sim.add_argument("--ui", action="store_true", help="Launch offline browser visual debugger (simulator/web_preview)")
    p_sim.add_argument("--ui-port", type=int, default=0, help="Port for --ui visual debugger (default: auto)")
    p_sim.add_argument("--gateway-port", type=int, default=0, help="Port for simulated :9080 reverse-proxy gateway (default: auto)")
    p_sim.add_argument("--stream-hz", type=float, default=0.0, help="Periodic synthetic frame rate for active continuous streams")
    p_sim.add_argument("--scenario", help="JSON scenario timeline file to replay against the running app")
    p_sim.add_argument("--report", help="Write structured JSON audit report to this path on exit")

    p_ta = sub.add_parser("test-app", help="Run an app's tests/ suite with studio simulator and SDK injected into PYTHONPATH")
    p_ta.add_argument("source", help="App source directory containing tests/")
    p_ta.add_argument("-p", "--pattern", default="test*.py", help="unittest discovery filename pattern (default: test*.py)")
    p_ta.add_argument("--allow-empty", action="store_true", help="Exit 0 with skipped notice when tests/ directory is absent")

    p_pack = sub.add_parser("pack-app", help="Package an app source directory into a .vbot archive")
    p_pack.add_argument("source", help="App source directory")
    p_pack.add_argument("--output", required=True, help="Output .vbot file path")
    p_pack.add_argument("--resource-compression", choices=("none", "auto", "flac", "zstd", "zip"), default="none")
    p_pack.add_argument("--resource-codecs", help="JSON file mapping resource paths to codecs")
    p_pack.add_argument("--resource-inputs", help="JSON file mapping external compressed inputs")

    p_val = sub.add_parser("validate", help="Validate a built .vbot package")
    p_val.add_argument("package", help="Path to .vbot archive")

    args = parser.parse_args()
    return {
        "doctor": cmd_doctor,
        "lookup": cmd_lookup,
        "new-app": cmd_new_app,
        "check": cmd_check,
        "sim": cmd_sim,
        "test-app": cmd_test_app,
        "pack-app": cmd_pack_app,
        "validate": cmd_validate,
        "test": cmd_test,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
