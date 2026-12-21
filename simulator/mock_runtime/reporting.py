"""Validate report destinations before launch and publish complete reports atomically."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile


class OutputConflict(ValueError):
    """A selected output could overwrite project files or another input."""


def _same(left: Path, right: Path) -> bool:
    return left == right or (left.exists() and right.exists() and left.samefile(right))


def report_path(report, source, scenario=None, output=None, *, delivery=False, audit=None) -> Path | None:
    if not report:
        return None
    path = Path(report)
    if path.is_symlink():
        raise OutputConflict("A report cannot replace a link")
    path = path.resolve()
    if path.suffix.lower() != ".json" or path.is_relative_to(Path(source).resolve()):
        raise OutputConflict("Choose a .json report path outside the app")
    for other in (scenario, output, audit):
        if other:
            target = Path(other).resolve()
            if _same(path, target) or path in target.parents or target in path.parents:
                raise OutputConflict("Reports, scenario and archive must have separate paths")
    if any(parent.exists() and not parent.is_dir() for parent in path.parents):
        raise OutputConflict("The report must be inside a directory")
    if path.exists():
        # Let agents repeat a command, but never replace unrelated JSON.
        try:
            with path.open("rb") as stream:
                prefix = stream.read(64)
                kind = "studio_delivery_version" if delivery else "studio_report_version"
                owned = prefix.startswith(('{' + f'\n  "{kind}": 1,').encode("ascii"))
        except OSError as exc:
            raise OutputConflict("Cannot inspect the report destination") from exc
        if not owned:
            raise OutputConflict("Report path already contains another file. Choose a new .json path.")
    return path


def write_report(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".vpp-report-", dir=path.parent) as folder:
        temporary = Path(folder) / "audit.json"
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8", newline="\n")
        os.replace(temporary, path)
