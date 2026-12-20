"""Test entry point for both normal and isolated Python installations."""
import json
import os
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    root = Path(os.environ["VPP_STUDIO_ROOT"])
    sys.path[:0] = [str(root), str(root / "sdk/python"), str(Path.cwd() / "device"), str(Path.cwd())]
    result = unittest.main(module=None, exit=False).result
    if path := os.environ.get("VPP_STUDIO_TEST_COUNTS"):
        counts = {"run": result.testsRun, "skipped": len(result.skipped),
                  "expected_failures": len(result.expectedFailures)}
        Path(path).write_text(json.dumps(counts), encoding="utf-8")
    if result.testsRun == len(result.skipped):
        print("No active app tests discovered", file=sys.stderr)
        raise SystemExit(5)
    raise SystemExit(0 if result.wasSuccessful() else 1)
