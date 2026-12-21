"""Run local Device programs and tests on disposable copies of their project."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat

from tools.packager.file_ops import is_link, open_source
from tools.packager.privacy import is_private


def copy_project(source: Path, destination: Path, *, tests: bool = False) -> None:
    """Keep writes relative to cwd, __file__ and runtime.resources out of the source tree."""
    def select(directory, names):
        base = Path(directory)
        skip = {"__pycache__"}
        if base == source:
            skip.update({".git", ".venv", ".vpp"})
            if not tests:
                skip.update({"dev", "tests"})
        for name in names:
            if name in skip or name.endswith(".pyc") or is_private(name):
                skip.add(name)
                continue
            path = base / name
            if is_link(path):
                raise ValueError(f"Unexpected link in project: {path.relative_to(source)}")
        return skip

    def copy_file(path, target):
        if not stat.S_ISREG(os.lstat(path).st_mode):
            raise ValueError("Only regular files are supported in a project")
        with os.fdopen(open_source(Path(path)), "rb") as src, open(target, "xb") as out:
            shutil.copyfileobj(src, out)

    shutil.copytree(source, destination, ignore=select, copy_function=copy_file)
