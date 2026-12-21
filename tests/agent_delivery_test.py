"""Black-box acceptance of the Agent workflow, shared with native Windows ZIP tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from simulator.mock_runtime.mcp_client import ContractMismatch, compare_tools, list_tools


class ContractTest(unittest.IsolatedAsyncioTestCase):
    async def test_collect_all_pages_and_compare_schemas(self):
        first = {"name": "first", "inputSchema": {"type": "object", "additionalProperties": False}}
        other = {"name": "other", "inputSchema": {}, "outputSchema": {"type": "object"}}

        async def request(method, params):
            self.assertEqual(method, "tools/list")
            if not params:
                return {"tools": [other], "nextCursor": "page-two"}
            self.assertEqual(params, {"cursor": "page-two"})
            return {"tools": [first]}

        declared = [first, other]
        self.assertEqual(compare_tools(declared, await list_tools(request)), ["first", "other"])
        for invalid in ([first], [first, other, other], [first, other, dict(first, name="extra")],
                        [first, dict(other, outputSchema={})], [first, dict(other, inputSchema={"foo": 2})],
                        [dict(first, inputSchema={"type": "object", "additionalProperties": 0}), other]):
            with self.assertRaises(ContractMismatch):
                compare_tools(declared, invalid)

        async def repeated(method, params):
            return {"tools": [], "nextCursor": "same"}

        with self.assertRaises(ContractMismatch):
            await list_tools(repeated)


class AgentDeliveryTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix="studio 交付 ")
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        self.app = self.path / "demo"
        self.out = self.path / "demo.vbot"
        self.delivery = self.path / "delivery.json"

    def cli(self, *args, failure=None):
        command = [sys.executable, "-X", "utf8", str(ROOT / "tools/cli/vpp_dev.py"), *map(str, args)]
        proc = subprocess.run(command, capture_output=True, encoding="utf-8", cwd=self.path, timeout=60)
        self.assertEqual(proc.returncode == 0, not failure, (args, proc.stdout, proc.stderr))
        data = json.loads(proc.stdout)
        self.assertEqual(data["ok"], not failure)
        if failure:
            self.assertEqual(data["stage"], failure)
            for key in ("code", "message", "hint"):
                self.assertTrue(data[key], key)
            self.assertNotIn("delivery", data)
            self.assertNotIn("output", data)
        return data

    def create(self, *components):
        return self.cli("new-app", "demo", "--output", self.app, "--components", *components)

    def verify(self, *args, failure=None):
        return self.cli("verify", self.app, "--duration", ".1", "--delivery-report", self.delivery,
                        "--output", self.out, *args, failure=failure)

    def test_automation_failures_have_one_json_result(self):
        self.create("agent")
        for args, stage in [
            (["new-app", "demo", "--output", self.app], "new-app"),
            (["verify", self.app, "--duration", "bad"], "arguments"),
            (["unknown-command"], "arguments"),
            (["check", "missing"], "check"),
            (["build", "missing"], "check"),
            (["test-app", self.app], "tests"),
            (["validate", "missing.vbot"], "validate"),
            (["pack-app", "missing", "--output", self.out], "pack"),
            (["lookup", "unavailable_topic_xyz", "--format", "json"], "lookup"),
            (["sim", self.app, "--duration", "-1"], "sim"),
        ]:
            with self.subTest(command=args[0]):
                self.cli(*args, failure=stage)

    def test_agent_only_delivery_and_output_conflicts(self):
        self.create("agent")
        result = self.verify()
        report = json.loads(self.delivery.read_text(encoding="utf-8"))
        self.assertEqual(report, result["delivery"])
        self.assertEqual(report["simulation"], "skipped")
        self.assertIn("agent_skill_execution", report["not_verified"])
        self.assertNotIn("device_simulation", report["verified"])
        self.assertEqual(report["artifact"]["sha256"], hashlib.sha256(self.out.read_bytes()).hexdigest())
        self.assertEqual(report["artifact"]["bytes"], self.out.stat().st_size)
        self.assertEqual(report["artifact"]["filename"], self.out.name)
        self.assertNotIn(str(self.path), str(report))
        self.verify()
        self.assertEqual(self.verify("--scenario", self.delivery, failure="check")["code"], "OUTPUT_CONFLICT")
        self.delivery.write_text('{"owner":"user"}', encoding="utf-8")
        self.assertEqual(self.verify(failure="check")["code"], "OUTPUT_CONFLICT")
        self.assertEqual(json.loads(self.delivery.read_text(encoding="utf-8")), {"owner": "user"})

    def test_default_verify_checks_real_mcp_server_before_calling_tools(self):
        self.create("agent", "device", "--agent-tool")
        main = self.app / "device/main.py"
        original = main.read_text(encoding="utf-8")
        # A default verification must not execute the handler, even for a tool named app_info.
        marker = self.path / "invoked"
        edited = original.replace("        return {", f"        Path({str(marker)!r}).touch()\n        return {{")
        self.assertNotEqual(edited, original)
        main.write_text(edited, encoding="utf-8")
        success = self.verify()
        self.assertFalse(marker.exists())
        self.assertEqual(success["delivery"]["tools_not_called"], ["app_info"])
        old = (self.out.read_bytes(), self.delivery.read_bytes())
        for change, field in [
            ('tools[0]["name"] = "app_status"', "app_info"),
            ('tools[0]["inputSchema"]["properties"]["extra"] = {"type":"string"}', "inputSchema"),
            ('tools[0]["outputSchema"] = {"type":"object"}', "outputSchema"),
        ]:
            with self.subTest(field=field):
                code = edited.replace('return tools, {"app_info": app_info}',
                                      change + '\n    return tools, {tools[0]["name"]: app_info}')
                main.write_text(code, encoding="utf-8")
                failed = self.verify(failure="sim")
                self.assertEqual(failed["code"], "MCP_CONTRACT_MISMATCH")
                self.assertIn(field, failed["message"])
                self.assertEqual((self.out.read_bytes(), self.delivery.read_bytes()), old)
                self.assertFalse(marker.exists())

        main.write_text(edited, encoding="utf-8")
        result = self.verify("--call", "app_info")
        self.assertTrue(marker.exists())
        report = result["delivery"]
        self.assertEqual(report["tools_called"], ["app_info"])
        self.assertEqual(report["tools_not_called"], [])
        self.assertNotIn("run_id", self.delivery.read_text(encoding="utf-8"))
        self.assertNotIn("structuredContent", self.delivery.read_text(encoding="utf-8"))

    def test_delivery_is_separate_from_detailed_audit(self):
        self.create("device")
        scenario = self.path / "scenario.json"
        audit = self.path / "audit.json"
        scenario.write_text(json.dumps({"steps": [
            {"action": "asr", "params": {"text": "test input stays local"}},
            {"action": "assert", "params": {"ready_called": True}},
        ]}), encoding="utf-8")
        self.assertEqual(self.verify("--report", self.delivery, failure="check")["code"], "OUTPUT_CONFLICT")
        result = self.verify("--scenario", scenario, "--report", audit, "--detailed-report")
        self.assertEqual(result["delivery"]["assertions_passed"], 1)
        self.assertIn("scenario_assertions", result["delivery"]["verified"])
        self.assertIn("test input stays local", audit.read_text(encoding="utf-8"))
        self.assertNotIn("test input stays local", self.delivery.read_text(encoding="utf-8"))
        self.assertEqual(self.verify("--report", self.delivery, failure="check")["code"], "OUTPUT_CONFLICT")
