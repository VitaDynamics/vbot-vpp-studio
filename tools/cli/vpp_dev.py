#!/usr/bin/env python3
"""Create, simulate, test and package VBOT applications with VPP Studio."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import math
import tempfile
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
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tools" / "packager"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "checkers"))
sys.path.insert(0, str(REPO_ROOT / "sdk" / "python"))

from simulator.mock_runtime.reporting import OutputConflict, report_path, write_report
from app_checker import check_app  # noqa: E402
from file_ops import is_reserved
from package import PackageError, pack, validate  # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent))
from results import ArgumentParser, CommandError, failure
from vpp_lookup import format_lookup_markdown, list_topics_markdown, lookup  # noqa: E402

IDENTIFIER = re.compile(r"^[a-z][a-z0-9_-]{0,47}$")
TEMPLATES = ("agent-mcp-app", "device-web-app", "skill-only-app", "vpu-codec-app")


def _pkg_version(name: str) -> str | None:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


async def _probe_simulator():
    from simulator.mock_runtime import MockVppHost
    from simulator.mock_runtime.state import DEFAULT_JPEG
    async with MockVppHost(capabilities={"display.image.v1"}) as host:
        await host.runtime.ready()
        image = await host.robot.screen.show_image(DEFAULT_JPEG)
        await image.wait_shown(timeout=3)
        if not host.audit.ready_called or host.device.current_screen_image[0] != DEFAULT_JPEG:
            raise RuntimeError("Simulator did not receive the test image")
        await image.stop()
        return host.transport


def diagnose():
    info = {
        "python": sys.version.split()[0],
        "platform": sys.platform,
        "repo_root": str(REPO_ROOT),
        "sdk_bundled": (REPO_ROOT / "sdk/python/vbot_app_sdk/runtime.py").is_file(),
        "templates": [t for t in TEMPLATES if (REPO_ROOT / "templates" / t / "manifest.json").is_file()],
        "agent_skills": {a: (REPO_ROOT / a / "skills/vpp-app-verify/SKILL.md").is_file()
                         for a in (".agents", ".claude")},
    }
    errors = []
    if not (REPO_ROOT / "skills/vpp-app-verify/SKILL.md").is_file():
        errors.append("Missing Studio agent skills")
    elif not all(info["agent_skills"].values()):
        info["skills_fallback"] = "Open skills/ directly through AGENTS.md"
    if not info["sdk_bundled"] or len(info["templates"]) != len(TEMPLATES):
        errors.append("Incomplete Studio workspace")
    for name in ("mcp", "starlette", "uvicorn", "httpx", "jsonschema"):
        info[name + "_version"] = _pkg_version(name)
        try:
            importlib.import_module(name)
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    if os.name == "nt":
        try:
            importlib.import_module("win32api")
        except ImportError as exc:
            errors.append(f"pywin32: {exc}")
        try:
            importlib.import_module("tzdata")
        except ImportError as exc:
            errors.append(f"tzdata: {exc}")
    try:
        info["transport"] = asyncio.run(_probe_simulator())
    except Exception as exc:
        errors.append(f"simulator: {exc!r}")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "probe.vbot"
            pack(REPO_ROOT / "templates/skill-only-app", output)
            validate(output)
        info["pack_validate"] = True
    except Exception as exc:
        info["pack_validate"] = False
        errors.append(f"pack/validate: {exc!r}")
    if (REPO_ROOT / "runtime/runtime-manifest.json").is_file():
        from resource_codec import _flac, _zstd
        for codec in (_flac, _zstd):
            try:
                codec()
            except Exception as exc:
                errors.append(f"{codec.__name__}: {exc}")
    info.update(ok=not errors, errors=errors)
    if errors:
        info["code"] = "DOCTOR_FAILED"
        info["note"] = ("Extract the complete Windows ZIP again."
                        if (REPO_ROOT / "runtime/runtime-manifest.json").is_file()
                        else "Run python vpp.py doctor --repair. See skills/vpp-workspace-setup/SKILL.md.")
    return info


def cmd_doctor(_args):
    info = diagnose()
    if not info["ok"]:
        return failure("doctor", CommandError("DOCTOR_FAILED", "Environment checks failed", info["note"]), info)
    return info


def cmd_new_app(args):
    app_id = args.app_id
    if not IDENTIFIER.fullmatch(app_id) or is_reserved(app_id):
        raise CommandError("INVALID_APP_ID", "Invalid or reserved app ID",
                           "Use ^[a-z][a-z0-9_-]{0,47}$ and avoid reserved filenames.")
    target = Path(args.output).resolve() if args.output else (REPO_ROOT / "apps" / app_id)
    if target.exists():
        raise CommandError("APP_EXISTS", f"Output directory already exists: {target}",
                           "Reuse the existing project or select a different destination.")
    if args.components is not None:
        from components import create_project
        create_project(target, app_id, args.components, lan_page=args.lan_page, agent_tool=args.agent_tool)
        return {"ok": True, "app_id": app_id, "components": args.components, "output": str(target)}
    if args.lan_page or args.agent_tool:
        raise ValueError("Use --components with --lan-page or --agent-tool")
    template_dir = REPO_ROOT / "templates" / args.template
    shutil.copytree(template_dir, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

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
        path.write_text(text, encoding="utf-8", newline="\n")

    return {"ok": True, "app_id": app_id, "template": args.template, "output": str(target)}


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


def cmd_check(args):
    res = check_app(Path(_resolve_input_path(args.source)), list_files=args.files)
    return res if res["ok"] else failure("check", "Static checks failed", res)


def cmd_sim(args):
    from simulator.mock_runtime.runner import run_cli

    args.app_dir = _resolve_input_path(args.source)
    args.open_browser = args.command == "dev" and not args.no_browser
    if args.command == "dev":
        checked = check_app(Path(args.app_dir))
        if not checked["ok"]:
            return failure("check", "Static checks failed", checked)
        args.ui = True
    if args.usb_dir:
        args.usb_dir = _resolve_input_path(args.usb_dir)
    if args.scenario:
        args.scenario = _resolve_input_path(args.scenario)
    if args.detailed_report and not args.report:
        raise ValueError("--detailed-report requires --report")
    if not math.isfinite(args.duration) or args.duration < 0:
        raise ValueError("Use a finite non-negative duration")
    return asyncio.run(run_cli(args))


def cmd_test_app(args):
    app_dir = Path(_resolve_input_path(args.source))
    if not app_dir.is_dir():
        raise ValueError(f"App directory not found: {app_dir}")
    if not (app_dir / "tests").is_dir():
        if args.allow_empty:
            return {"ok": True, "app_dir": str(app_dir), "skipped": True, "reason": "no tests/ directory"}
        raise ValueError(f"Tests directory not found in {app_dir}")

    from simulator.mock_runtime.workspace import copy_project
    with tempfile.TemporaryDirectory(prefix="vpp-test-") as tmp:
        work = Path(tmp) / "project" / app_dir.name
        copy_project(app_dir, work, tests=True)
        counts = Path(tmp) / "counts.json"
        status = _run_tests(work, args, counts)
        if status == 5:
            raise RuntimeError("No active tests found in tests/. Add tests matching test*.py.")
        if status or not counts.is_file():
            raise RuntimeError("App tests failed. See test output on stderr.")
        totals = json.loads(counts.read_text(encoding="utf-8"))
        fields = ("run", "skipped", "expected_failures")
        if any(type(totals.get(key)) is not int or totals[key] < 0 for key in fields):
            raise RuntimeError("Invalid app test counts")
        return {"ok": True, "tests": "passed", "test_counts": {key: totals[key] for key in fields}}


def _run_tests(app_dir, args, counts):
    tests_dir = app_dir / "tests"
    env = os.environ.copy()
    py_paths = [str(REPO_ROOT), str(REPO_ROOT / "sdk" / "python")]
    if (app_dir / "device").is_dir():
        py_paths.append(str(app_dir / "device"))
    existing = env.get("PYTHONPATH")
    if existing:
        py_paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(py_paths)
    env["VPP_STUDIO_ROOT"] = str(REPO_ROOT)
    env["VPP_STUDIO_TEST_COUNTS"] = str(counts)

    cmd = [
        sys.executable, "-X", "utf8", str(Path(__file__).with_name("run_app_tests.py")), "discover",
        "-s", str(tests_dir),
        "-p", args.pattern,
        "-v",
    ]
    return subprocess.run(cmd, cwd=str(app_dir), env=env, stdout=sys.stderr,
                          timeout=getattr(args, "timeout", None)).returncode


def cmd_pack_app(args):
    codecs = json.loads(Path(args.resource_codecs).read_text(encoding="utf-8")) if args.resource_codecs else None
    inputs = json.loads(Path(args.resource_inputs).read_text(encoding="utf-8")) if args.resource_inputs else None
    output = Path(args.output)
    result = pack(Path(_resolve_input_path(args.source)), output, overwrite=True,
                  resource_compression=args.resource_compression, resource_codecs=codecs, resource_inputs=inputs)
    return {"ok": True, "output": str(output), "bytes": output.stat().st_size, "result": asdict(result)}


def cmd_validate(args):
    return {"ok": True, "result": asdict(validate(Path(args.package)))}


def _build(args, result) -> None:
    source = Path(_resolve_input_path(args.source))
    checked = check_app(source)
    result["warnings"] = checked["warnings"]
    if not checked["ok"]:
        result["errors"] = checked["errors"]
        raise ValueError("Static checks failed")
    manifest = json.loads((source / "manifest.json").read_text(encoding="utf-8"))
    app_id, version = manifest.get("app_id", ""), manifest.get("version", "")
    if (not isinstance(app_id, str) or not IDENTIFIER.fullmatch(app_id) or is_reserved(app_id)
            or not isinstance(version, str) or not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}", version)):
        raise ValueError("Invalid app_id or version")
    output = Path(args.output) if args.output else REPO_ROOT / "dist" / f"{app_id}-{version}.vbot"
    if output.is_symlink() or output.suffix.lower() != ".vbot" or output.resolve().is_relative_to(source):
        raise OutputConflict("Choose a .vbot output outside the app")
    verifying = args.command == "verify"
    if verifying:
        from verify import verify_simulation
        if args.detailed_report and not args.report:
            raise ValueError("--detailed-report requires --report")
        args.report = report_path(args.report, source, args.scenario, output)
        args.delivery_report = report_path(args.delivery_report, source, args.scenario, output,
                                           delivery=True, audit=args.report)
        result.update(stage="sim", simulation={"status": "failed"})
        asyncio.run(verify_simulation(source, manifest, args, result["simulation"]))

    result["stage"] = "tests"
    if (source / "tests").is_dir():
        result["tests"] = "failed"
        test = argparse.Namespace(source=str(source), pattern="test*.py", allow_empty=False,
                                  timeout=120 if verifying else None)
        result["test_counts"] = cmd_test_app(test)["test_counts"]
        result["tests"] = "passed"
    else:
        result["tests"] = "no tests directory"

    result["stage"] = "pack"
    packed = pack(source, output, overwrite=True)
    result["stage"] = "validate"
    if validate(output).payload_digest != packed.payload_digest:
        raise PackageError("Published payload differs from validated archive")
    with output.open("rb") as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    result.update(ok=True, stage="complete", app_id=app_id, version=version,
                  required_capabilities=manifest.get("compatibility", {}).get("required_capabilities", []),
                  optional_capabilities=manifest.get("compatibility", {}).get("optional_capabilities", []),
                  output=str(output.resolve()), bytes=output.stat().st_size,
                  sha256=digest.hexdigest(), payload_digest=packed.payload_digest)

    if verifying:
        from delivery import delivery_summary
        result["stage"] = "delivery"
        result["delivery"] = delivery_summary(result, manifest)
        if args.delivery_report:
            write_report(args.delivery_report, result["delivery"])
            result["delivery_report"] = str(args.delivery_report)
        result["stage"] = "complete"


def cmd_build(args):
    result = {"ok": False, "stage": "check"}
    try:
        _build(args, result)
    except Exception as exc:
        if result["stage"] == "delivery":
            # A validated archive exists, but delivery as requested did not finish.
            return failure("delivery", exc)
        return failure(result["stage"], exc, result)
    return result


def cmd_studio(args):
    from studio import serve
    asyncio.run(serve(REPO_ROOT, not args.no_browser))


def cmd_lookup(args):
    if args.list or not args.queries:
        topics = list_topics_markdown()
        if args.format == "json":
            return {"ok": True, "topics": topics.splitlines()}
        print(topics)
        return
    res = lookup(args.queries, include_recipe=not args.no_recipe, include_guide=args.with_guide)
    if not (res["capabilities"] or res["extra_topics"]):
        return failure("lookup", "No matching capabilities or topics", res)
    if args.format == "json":
        return {"ok": True, **res}
    print(format_lookup_markdown(res))


def cmd_test(_args):
    run = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "unittest", "discover", "-s", str(REPO_ROOT / "tests"), "-p", "*_test.py", "-v"],
        cwd=str(REPO_ROOT), stdout=sys.stderr,
    )
    if run.returncode:
        raise RuntimeError("Studio tests failed")
    return {"ok": True, "tests": "passed"}


def parse_args():
    parser = ArgumentParser(prog="vpp.py", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="Check the environment, SDK and simulator",
                   description="Run python vpp.py doctor --repair to reinstall managed dependencies in a source checkout.")
    p_lkp = sub.add_parser("lookup", help="Token-efficient single-call lookup for capabilities, exact SDK signatures, limits, and runnable recipes")
    p_lkp.add_argument("queries", nargs="*", help="Capability IDs or topic keywords (e.g. bev depth ear_light teleop)")
    p_lkp.add_argument("--list", action="store_true", help="Print compact index of all topics, capabilities, max_hz, and recipes")
    p_lkp.add_argument("--format", choices=("md", "json"), default="md")
    p_lkp.add_argument("--no-recipe", action="store_true", help="Omit runnable recipe code for an even smaller response")
    p_lkp.add_argument("--with-guide", action="store_true", help="Inline only the matching developer guide section(s)")
    sub.add_parser("test", help="Run repository test suite (simulator, templates, packager, checkers)")

    p_new = sub.add_parser("new-app", help="Create a new VPP 1.0.0 app from a template")
    p_new.add_argument("app_id", help="Unique app_id matching ^[a-z][a-z0-9_-]{0,47}$")
    mode = p_new.add_mutually_exclusive_group()
    mode.add_argument("--template", choices=TEMPLATES, default="agent-mcp-app")
    mode.add_argument("--components", nargs="+", choices=("agent", "device"), help="Select one or both components")
    p_new.add_argument("--lan-page", action="store_true", help="Include a local network status page (Device)")
    p_new.add_argument("--agent-tool", action="store_true", help="Connect Agent to a read-only Device tool")
    p_new.add_argument("--output", help="Target directory (default: apps/<app_id>)")

    p_chk = sub.add_parser("check", help="Run static capability, schema, and contract checks on an app")
    p_chk.add_argument("source", help="App source directory")
    p_chk.add_argument("--files", action="store_true", help="Preview the package file list including build/files.json")

    studio = sub.add_parser("studio", help="Start the local browser workspace")
    studio.add_argument("--no-browser", action="store_true")
    build = sub.add_parser("build", help="Check, run available tests, pack and validate")
    build.add_argument("source")
    build.add_argument("--output")
    verify = sub.add_parser("verify", help="Check, simulate Device headlessly, test, pack and validate. Emits JSON.")
    verify.add_argument("source", help="App source directory")
    verify.add_argument("--output", help="Archive path (default: dist/<app_id>-<version>.vbot)")
    verify.add_argument("--duration", type=float, default=1.0, help="Seconds to observe the app after probes (default: 1)")
    verify.add_argument("--call", help="Exercise one internal tool during simulation")
    verify.add_argument("--arguments", default="{}", help="JSON object for --call")
    verify.add_argument("--scenario", help="Replay a simulator scenario before probes")
    verify.add_argument("--report", help="Write a simulator audit .json outside the app")
    verify.add_argument("--delivery-report", help="Write a shareable JSON summary after verification and packaging")
    verify.add_argument("--detailed-report", action="store_true", help="Include speech, parameters and events in --report")
    p_sim = sub.add_parser("sim", aliases=["dev"], help="Run an unmodified VPP app locally inside simulator/mock_runtime")
    p_sim.add_argument("source", help="App source directory")
    p_sim.add_argument("--usb-dir", help="Optional local folder mounted as a virtual read-only USB drive")
    p_sim.add_argument("--no-browser", action="store_true", help="Do not open browser on dev")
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

    p_sim.add_argument("--detailed-report", action="store_true", help="Include speech, parameters and events in --report")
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

    return parser.parse_args()


def main() -> int:
    handlers = {
        "doctor": cmd_doctor,
        "dev": cmd_sim,
        "build": cmd_build,
        "verify": cmd_build,
        "studio": cmd_studio,
        "lookup": cmd_lookup,
        "new-app": cmd_new_app,
        "check": cmd_check,
        "sim": cmd_sim,
        "test-app": cmd_test_app,
        "pack-app": cmd_pack_app,
        "validate": cmd_validate,
        "test": cmd_test,
    }
    stage = "arguments"
    try:
        args = parse_args()
        stage = {"test-app": "tests", "test": "tests", "pack-app": "pack", "dev": "sim"}.get(
            args.command, args.command)
        result = handlers[args.command](args)
    except Exception as exc:
        result = failure(stage, exc)
    if result is None:  # Markdown lookup or an interactive session already printed its startup message.
        return 0
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else (2 if stage == "arguments" else 1)


if __name__ == "__main__":
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            stream.reconfigure(encoding="utf-8")
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
