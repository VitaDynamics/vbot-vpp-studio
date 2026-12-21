"""Offline regression checks for package contents, disposable runs and shared reports."""
from __future__ import annotations

import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/cli")]
from components import create_project
from vpp_dev import check_app, pack, PackageError, validate
from simulator.mock_runtime import MockVppHost, run_scenario
from tools.windows import build as release


class PublicationTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="vpp 审查 ")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.source = self.root / "demo"
        create_project(self.source, "demo", ["device"])
        self.output = self.root / "demo.vbot"
        self.report = self.root / "report.json"
        self.scenario = self.root / "scenario.json"

    def verify(self, *opts, ok=True):
        cmd = [sys.executable, "-X", "utf8", str(ROOT / "tools/cli/vpp_dev.py"), "verify",
               str(self.source), "--output", str(self.output), "--duration", "0.08", *map(str, opts)]
        proc = subprocess.run(cmd, cwd=self.root, capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(proc.returncode, 0 if ok else 1, (proc.stdout, proc.stderr))
        result = json.loads(proc.stdout)
        self.assertEqual(result["ok"], ok)
        return result

    def test_private_names_blocked_in_source_and_payload(self):
        config = self.source / "config"
        config.mkdir()
        for name in (".env", ".env.local", ".ENV.Production", "runtime.json", "runtime.local.json",
                     "debug.log", "client.log.1.gz", "sample.pem", "auth.KEY", "id_rsa", "credentials.json"):
            with self.subTest(name=name):
                sample = config / name
                sample.write_text("non-sensitive fixture", encoding="utf-8")
                self.assertFalse(check_app(self.source)["ok"])
                with self.assertRaisesRegex(PackageError, "private file"):
                    pack(self.source, self.output)
                sample.unlink()

        (config / ".env.local").write_text("legacy fixture", encoding="utf-8")
        # Emulate a package produced by the previous filename policy.
        with patch("package.is_private", return_value=False):
            pack(self.source, self.output)
        with self.assertRaisesRegex(PackageError, "private file"):
            validate(self.output)
        self.assertEqual(self.verify(ok=False)["stage"], "check")

    def test_simulation_and_tests_do_not_change_payload(self):
        main = self.source / "device/main.py"
        main.write_text(main.read_text(encoding="utf-8").replace(
            "    await runtime.ready()", """    from pathlib import Path
    Path("device/debug.log").write_text("temporary")
    Path(__file__).with_name("scratch.json").write_text("{}")
    await runtime.ready()"""), encoding="utf-8")
        tests = self.source / "tests"
        tests.mkdir()
        (tests / "test_write.py").write_text("""import unittest
from pathlib import Path
class TestOutput(unittest.TestCase):
    def test_isolation(self):
        self.assertFalse(Path("device/scratch.json").exists())
        Path("device/test-state.json").write_text("{}")
""", encoding="utf-8")
        before = check_app(self.source, list_files=True)["package_files"]
        result = self.verify()
        self.assertEqual(result["tests"], "passed")
        self.assertEqual(check_app(self.source, list_files=True)["package_files"], before)
        with zipfile.ZipFile(self.output) as z:
            with tarfile.open(fileobj=io.BytesIO(z.read("payload.tar"))) as t:
                self.assertEqual(sorted(t.getnames()), before)

    def test_scenario_and_unrelated_json_survive_output_conflicts(self):
        initial = b'{"steps":[]}'
        self.scenario.write_bytes(initial)
        self.report.write_bytes(b'{"settings":1}')
        for path in (self.scenario, self.report, self.source / "manifest.json"):
            result = self.verify("--scenario", self.scenario, "--report", path, ok=False)
            self.assertEqual(result["code"], "OUTPUT_CONFLICT")
            self.assertEqual(result["stage"], "check")
        self.assertEqual(self.scenario.read_bytes(), initial)
        self.assertEqual(self.report.read_bytes(), b'{"settings":1}')
        self.assertFalse(self.output.exists())

    def test_report_modes_and_assertion_failure(self):
        marker = "only visible with explicit detail"
        steps = [
            {"action": "asr", "params": {"text": marker}},
            {"action": "assert", "params": {"ready_called": True, "counts": {"speeches": 0}}},
        ]
        self.scenario.write_text(json.dumps({"steps": steps}), encoding="utf-8")
        args = ["--scenario", self.scenario, "--report", self.report]
        result = self.verify(*args)
        self.assertEqual(result["simulation"]["assertions_passed"], 1)
        summary = self.report.read_text(encoding="utf-8")
        self.assertNotIn(marker, summary)
        self.assertNotIn("timeline", json.loads(summary))
        self.verify(*args, "--detailed-report")
        self.assertIn(marker, self.report.read_text(encoding="utf-8"))
        saved = self.output.read_bytes()
        steps[1]["params"]["counts"]["speeches"] = 1
        self.scenario.write_text(json.dumps({"steps": steps}), encoding="utf-8")
        failed = self.verify(*args, ok=False)
        self.assertEqual(failed["code"], "SCENARIO_ASSERTION_FAILED")
        self.assertNotIn(marker, json.dumps(failed))
        self.assertEqual(self.output.read_bytes(), saved)

    def test_windows_instructions_match_the_offline_launcher(self):
        for doc in ("README.md", "docs/windows.md"):
            english = (ROOT / doc).read_text(encoding="utf-8")
            self.assertNotRegex(english, r"[\u3400-\u9fff]")
            self.assertIn("Build and validate", english)
            self.assertIn("Diagnostics", english)
            for path in (doc, doc.replace(".md", ".zh-CN.md")):
                self.assertIn("**VPP Studio.exe**", (ROOT / path).read_text(encoding="utf-8"))
        if (ROOT / "runtime/runtime-manifest.json").is_file():
            self.assertEqual((ROOT / "VPP Studio.exe").read_bytes(), (ROOT / "vpp.exe").read_bytes())

    def test_release_rejects_unknown_files_and_changed_sources(self):
        for name in ("docs/local.md", "docs/dev.log", "apps/demo/device/main.py", "README.md"):
            with self.subTest(name=name):
                data = io.BytesIO()
                with zipfile.ZipFile(data, "w") as z:
                    for launcher in ("vpp.exe", "VPP Studio.exe"):
                        z.writestr("vbot-vpp-studio/" + launcher, b"fixture")
                    z.writestr("vbot-vpp-studio/" + name, b"uncommitted")
                with self.assertRaisesRegex(ValueError, "release file"):
                    release.audit_archive(data, {"README.md": b"expected"})


class ScenarioTest(unittest.IsolatedAsyncioTestCase):
    async def test_speech_assertion_and_summary(self):
        async with MockVppHost() as host:
            host.audit.speeches.append({"text": "synthetic battery reminder"})
            await run_scenario(host, {"steps": [
                {"action": "assert", "params": {"last_speech_contains": "battery", "counts": {"speeches": 1}}}
            ]})
            self.assertEqual(host.build_report()["assertions_passed"], 1)
            self.assertNotIn("battery", json.dumps(host.build_report()))
            self.assertIn("battery", json.dumps(host.build_report(detailed=True)))
            with self.assertRaises(ValueError):
                await run_scenario(host, {"steps": [{"action": "assert", "params": {"unknown": 0}}]})
