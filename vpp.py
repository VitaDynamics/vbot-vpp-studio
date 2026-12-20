#!/usr/bin/env python3
"""Run Studio from a checkout. No activation, global installs or GUI required."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / "sdk/requirements-studio.lock"
CLI = ROOT / "tools/cli/vpp_dev.py"
RUNTIME_COMMANDS = {"doctor", "verify", "test", "test-app", "sim", "dev", "studio", "build"}


def prepare(*, repair: bool = False) -> Path:
    # Keep the user's .venv intact. A checkout may be shared by several interpreters.
    location = hashlib.sha256(os.fsencode(sys.base_prefix) + os.fsencode(ROOT)).hexdigest()[:10]
    target = f"{sys.implementation.cache_tag}-{sysconfig.get_platform()}-{location}"
    env = ROOT / ".vpp" / target
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    stamp = env / ".studio-ready"
    key = hashlib.sha256(LOCK.read_bytes()).hexdigest()
    intact = python.is_file() and (env / "pyvenv.cfg").is_file()
    if not repair and intact and stamp.is_file() and stamp.read_text(encoding="ascii") == key:
        return python

    print(f"Preparing Studio dependencies in {env}", file=sys.stderr)
    uv = shutil.which("uv")
    if not uv or not intact:
        if uv:
            command = [uv, "venv", "--python", sys.executable, str(env)]
        else:
            command = [sys.executable, "-I", "-X", "utf8", "-m", "venv", str(env)]
        subprocess.run(command, check=True, stdout=sys.stderr)

    # Only install into a valid virtual environment, even after an interrupted setup.
    command = ([uv, "pip", "install", "--python", str(python)] if uv else
               [str(python), "-I", "-X", "utf8", "-m", "pip", "--require-virtualenv",
                "--disable-pip-version-check", "--no-input", "--quiet", "install"])
    if wheels := os.environ.get("VPP_WHEELHOUSE"):
        command.extend(["--no-index", "--find-links", str(Path(wheels).resolve(strict=True))])
    if repair:
        command.append("--reinstall" if uv else "--force-reinstall")
    stamp.unlink(missing_ok=True)
    command.extend(["--only-binary=:all:", "--require-hashes", "-r", str(LOCK)])
    subprocess.run(command, check=True, stdout=sys.stderr)
    stamp.write_text(key, encoding="ascii")
    return python


def main() -> int:
    args = sys.argv[1:]
    try:
        if sys.implementation.name != "cpython" or not (3, 10) <= sys.version_info[:2] <= (3, 14):
            raise RuntimeError("Use CPython 3.10–3.14 or uv run --no-project --python 3.13 vpp.py")
        python = Path(sys.executable)
        if args and args[0] in RUNTIME_COMMANDS and not {"-h", "--help"}.intersection(args):
            repair = args == ["doctor", "--repair"]
            python = prepare(repair=repair)
            if repair:
                args = ["doctor"]
        command = [str(python), "-X", "utf8", str(CLI), *args]
        if os.name != "nt":
            os.execv(command[0], command)
        return subprocess.run(command).returncode
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(json.dumps({"ok": False, "stage": "setup", "code": "SETUP_FAILED", "message": str(exc),
                          "hint": "Check Python venv/pip or uv, wheel index or VPP_WHEELHOUSE. Retry doctor --repair."}))
        return 1


if __name__ == "__main__":
    if os.name == "nt":
        sys.stderr.reconfigure(encoding="utf-8")
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
