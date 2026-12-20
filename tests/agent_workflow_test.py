"""Agent contract. Exercise the same CLI on a source checkout and the Windows ZIP."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/cli"), str(ROOT / "sdk/python")]
from components import create_project
from simulator.mock_runtime import MockVppHost


class AgentWorkflowTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="vpp 工作区 ")
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.app = self.root / "demo"
        self.out = self.root / "demo.vbot"

    def verify(self, *options, failed=None):
        cmd = [sys.executable, "-X", "utf8", str(ROOT / "tools/cli/vpp_dev.py"),
               "verify", str(self.app), "--output", str(self.out), *options]
        run = subprocess.run(cmd, cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(run.returncode, int(bool(failed)), (run.stdout, run.stderr))
        result = json.loads(run.stdout)
        self.assertEqual(result["ok"], not failed, result)
        self.assertEqual(result["stage"], failed or "complete", result)
        if failed:
            self.assertNotIn("output", result)
        else:
            self.assertEqual(result["sha256"], hashlib.sha256(self.out.read_bytes()).hexdigest())
        return result

    def test_content_only_and_static_failure_preserve_artifact(self):
        create_project(self.app, "demo", ["agent"])
        result = self.verify()
        self.assertEqual(result["simulation"]["status"], "skipped")
        self.assertEqual(result["tests"], "no tests directory")
        previous = self.out.read_bytes()
        self.verify("--call", "missing", failed="sim")
        (self.app / "manifest.json").write_text("{", encoding="utf-8")
        self.assertTrue(self.verify(failed="check")["errors"])
        self.assertEqual(self.out.read_bytes(), previous)

    def test_device_exit_after_ready_is_a_failure(self):
        create_project(self.app, "demo", ["device"])
        entry = self.app / "device/main.py"
        text = entry.read_text(encoding="utf-8").replace(
            "await asyncio.Event().wait()", "await asyncio.sleep(0.12)\n    raise RuntimeError('demo crash')")
        entry.write_text(text, encoding="utf-8")
        result = self.verify("--duration", "0.6", failed="sim")
        self.assertIn("demo crash", result["message"])
        self.assertFalse(self.out.exists())

    def test_reports_app_test_failure(self):
        create_project(self.app, "demo", ["agent"])
        tests = self.app / "tests"
        tests.mkdir()
        self.assertIn("No active tests", self.verify(failed="tests")["message"])
        (tests / "test_demo.py").write_text("raise RuntimeError('test failure')\n", encoding="utf-8")
        self.assertEqual(self.verify(failed="tests")["tests"], "failed")
        self.assertFalse(self.out.exists())

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "Needs Studio runtime dependencies")
    def test_combined_services_and_bad_tool(self):
        create_project(self.app, "demo", ["agent", "device"], lan_page=True, agent_tool=True)
        audit = self.root / "audit.json"
        result = self.verify("--call", "app_info", "--duration", "0.1", "--report", str(audit))
        sim = result["simulation"]
        self.assertEqual(sim["status"], "passed")
        self.assertTrue(sim["ready_called"])
        self.assertEqual(sim["http"], {"web": 200})
        self.assertEqual(sim["tool_call"]["result"]["structuredContent"]["app_id"], "demo")
        self.assertEqual(json.loads(audit.read_text(encoding="utf-8"))["app_id"], "demo")
        old = self.out.read_bytes()
        failed = self.verify("--call", "missing", failed="sim")
        self.assertTrue(failed["simulation"]["tool_call"]["result"]["isError"])
        self.assertEqual(self.out.read_bytes(), old)

    def test_source_lock_keeps_release_wheels(self):
        lock = (ROOT / "sdk/requirements-studio.lock").read_text(encoding="utf-8")
        for name in ("dev", "win-amd64"):
            for line in (ROOT / f"sdk/requirements-{name}.lock").read_text(encoding="utf-8").splitlines():
                if line and not line.startswith("#"):
                    self.assertIn(line.split()[-1], lock)


class TemporaryDirectoryTest(unittest.IsolatedAsyncioTestCase):
    async def test_long_temp_directory_uses_loopback(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory) / ("vpp" * 28)
            folder.mkdir()
            with patch.object(tempfile, "tempdir", str(folder)), patch.dict(os.environ, VPP_SIM_TRANSPORT=""):
                async with MockVppHost() as host:
                    self.assertEqual(host.transport, "tcp")
                    await host.runtime.ready()
                    self.assertTrue(host.audit.ready_called)
