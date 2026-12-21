"""Tests for templates, packager, static checker, catalogs, and real-process SimAppProcess."""
from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(REPO_ROOT / "tools" / "packager"))
sys.path.insert(0, str(REPO_ROOT / "tools" / "checkers"))

from app_checker import check_app  # noqa: E402
from package import Limits as PackageLimits, pack, validate  # noqa: E402
from simulator.mock_runtime import SimAppProcess  # noqa: E402

HAS_WEB_MCP_DEPS = all(
    importlib.util.find_spec(mod) is not None
    for mod in ("mcp", "starlette", "uvicorn", "httpx", "jsonschema")
)


class TemplatesPackagerAndRunnerTest(unittest.TestCase):
    def test_catalogs_and_schemas_are_valid_json(self):
        for folder in ("catalog", "schemas"):
            files = list((REPO_ROOT / folder).glob("*.json"))
            self.assertGreaterEqual(len(files), 2)
            for f in files:
                data = json.loads(f.read_text(encoding="utf-8"))
                self.assertIsInstance(data, dict)

    def test_actions_catalog_matches_simulator_and_omits_numeric_ids(self):
        from simulator.mock_runtime.state import VirtualDeviceState

        catalog = json.loads((REPO_ROOT / "catalog" / "actions.json").read_text(encoding="utf-8"))
        entries = catalog["actions"]
        self.assertEqual(len(entries), 22)
        names = [e["name"] for e in entries]
        self.assertEqual(len(set(names)), 22)
        self.assertTrue(all("id" not in e for e in entries))
        for removed in ("HIGH_BREATHE", "HAPPINESS", "PROUD", "SAXOPHONE", "LIFE_LOOP_GROUP_B"):
            self.assertNotIn(removed, names)

        dev = VirtualDeviceState()
        self.assertEqual([a["name"] for a in dev.actions_catalog], names)
        self.assertEqual([e["name"] for e in dev.expressions_catalog], names)
        self.assertTrue(all(list(e.keys()) == ["name"] for e in dev.expressions_catalog))

    def test_capabilities_routing_and_vpp_dev_lookup(self):
        caps = json.loads((REPO_ROOT / "catalog" / "capabilities.json").read_text(encoding="utf-8"))["capabilities"]
        guide = (REPO_ROOT / "docs" / "guides" / "vpp-sdk-developer-guide.md").read_text(encoding="utf-8")
        for cap in caps:
            self.assertIn("recipe", cap, f"missing recipe pointer for {cap['id']}")
            self.assertIn("guide_section", cap, f"missing guide_section for {cap['id']}")
            self.assertTrue((REPO_ROOT / cap["recipe"]).is_file(), f"broken recipe path: {cap['recipe']}")
            self.assertRegex(guide, rf"(?m)^### {re.escape(cap['guide_section'])}\b")

        cli = [sys.executable, str(REPO_ROOT / "tools" / "cli" / "vpp_dev.py"), "lookup"]
        p_list = subprocess.run(cli + ["--list"], capture_output=True, encoding="utf-8", check=True)
        self.assertLess(len(p_list.stdout), 4000)
        self.assertIn("perception.bev_map.v1", p_list.stdout)

        p_bev = subprocess.run(cli + ["bev", "depth", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        res_bev = json.loads(p_bev.stdout)
        self.assertEqual({c["id"] for c in res_bev["capabilities"]}, {"perception.bev_map.v1", "perception.depth.v1"})
        self.assertIn("recipes/10-bev-map-and-depth-streams/recipe.py", res_bev["recipes"])
        api_syms = {a["symbol"] for a in res_bev["apis"]}
        self.assertTrue({"device.Vision", "models.BevMapFrame", "models.DepthFrame"} <= api_syms)

        p_act = subprocess.run(cli + ["actions", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        res_act = json.loads(p_act.stdout)
        total_presets = sum(len(v) for v in res_act["action_expression_presets"].values())
        self.assertEqual(total_presets, 22)

        p_tel = subprocess.run(cli + ["teleop", "--with-guide"], capture_output=True, encoding="utf-8", check=True)
        self.assertIn("### 3.17", p_tel.stdout)
        self.assertIn("recipes/09-teleop-joystick-control/recipe.py", p_tel.stdout)

        power = subprocess.run(cli + ["power", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        info = json.loads(power.stdout)
        self.assertEqual({c["id"] for c in info["capabilities"]}, {"system.power_state.v1", "system.power_control.v1"})
        self.assertIn("device.System", {a["symbol"] for a in info["apis"]})
        zone = subprocess.run(cli + ["timezone", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(json.loads(zone.stdout)["capabilities"], [])
        self.assertIn("recipes/11-timezone-and-power/recipe.py", json.loads(zone.stdout)["recipes"])

        p_err = subprocess.run(cli + ["errors", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        self.assertIn("BAD_REQUEST", json.loads(p_err.stdout)["error_categories"]["arguments_and_protocol"])

        p_man = subprocess.run(cli + ["manifest", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        man_json = json.loads(p_man.stdout)
        self.assertIn("templates/agent-mcp-app/manifest.json", man_json["recipes"])
        self.assertIn("512 MiB", man_json["extra_topics"]["manifest"])

        p_lim = subprocess.run(cli + ["limits", "--with-guide"], capture_output=True, encoding="utf-8", check=True)
        self.assertIn("### 2.5", p_lim.stdout)
        self.assertIn("512 MiB", p_lim.stdout)

        p_snap = subprocess.run(cli + ["status", "--format", "json"], capture_output=True, encoding="utf-8", check=True)
        self.assertEqual(
            {c["id"] for c in json.loads(p_snap.stdout)["capabilities"]},
            {"sensor.bms_state.v1", "navigation.odometry.v1", "motion.state.v1"},
        )

    def test_new_app_check_pack_validate_all_templates(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            for idx, template in enumerate(("agent-mcp-app", "device-web-app", "skill-only-app", "vpu-codec-app")):
                app_id = f"studio-test-{idx}"
                app_dir = tmp_path / app_id
                out_vbot = tmp_path / f"{app_id}-1.0.0.vbot"
                proc = subprocess.run(
                    [sys.executable, str(REPO_ROOT / "tools" / "cli" / "vpp_dev.py"),
                     "new-app", app_id, "--template", template, "--output", str(app_dir)],
                    capture_output=True, encoding="utf-8", check=True,
                )
                self.assertTrue(json.loads(proc.stdout)["ok"])

                if template == "vpu-codec-app":
                    # Provide minimal valid AArch64 little-endian ELF header for packaging validation
                    elf_hdr = b"\x7fELF\x02\x01\x01" + b"\x00" * 9 + (2).to_bytes(2, "little") + (183).to_bytes(2, "little") + b"\x00" * 44
                    (app_dir / "device" / "codec_decode").write_bytes(elf_hdr)

                chk = check_app(app_dir)
                self.assertTrue(chk["ok"], f"{template} check failed: {chk}")

                packed = pack(app_dir, out_vbot)
                checked = validate(out_vbot)
                self.assertEqual(packed.manifest["app_id"], app_id)
                self.assertEqual(checked.payload_digest, packed.payload_digest)

    def test_external_repo_cli_sim_and_test_app_support(self):
        vpp_dev = str(REPO_ROOT / "tools" / "cli" / "vpp_dev.py")
        with tempfile.TemporaryDirectory() as tmp:
            ext_root = Path(tmp)
            app_rel = Path("apps") / "ext-sample"
            app_dir = ext_root / app_rel

            subprocess.run(
                [sys.executable, vpp_dev, "new-app", "ext-sample", "--template", "agent-mcp-app", "--output", str(app_rel)],
                cwd=str(ext_root),
                capture_output=True,
                encoding="utf-8",
                check=True,
            )

            # Without tests/: fails by default, passes with --allow-empty
            fail_empty = subprocess.run(
                [sys.executable, vpp_dev, "test-app", str(app_rel)],
                cwd=str(ext_root),
                capture_output=True,
                encoding="utf-8",
            )
            self.assertNotEqual(fail_empty.returncode, 0)

            ok_empty = subprocess.run(
                [sys.executable, vpp_dev, "test-app", str(app_rel), "--allow-empty"],
                cwd=str(ext_root),
                capture_output=True,
                encoding="utf-8",
                check=True,
            )
            self.assertTrue(json.loads(ok_empty.stdout)["skipped"])

            # Add an app test that imports simulator & SDK purely via injected PYTHONPATH / VPP_STUDIO_ROOT
            (app_dir / "tests").mkdir()
            (app_dir / "tests" / "test_external.py").write_text(
                "import os, unittest\n"
                "from pathlib import Path\n"
                "import vbot_app_sdk\n"
                "from simulator.mock_runtime import MockVppHost\n\n"
                "class ExternalAppTest(unittest.TestCase):\n"
                "    def test_imports_and_env(self):\n"
                "        self.assertTrue(Path(os.environ['VPP_STUDIO_ROOT']).is_dir())\n"
                "        self.assertIsNotNone(vbot_app_sdk.Runtime)\n"
                "        self.assertIsNotNone(MockVppHost)\n",
                encoding="utf-8",
            )
            run_tests = subprocess.run(
                [sys.executable, vpp_dev, "test-app", str(app_rel)],
                cwd=str(ext_root),
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(run_tests.returncode, 0, run_tests.stdout + run_tests.stderr)

            if HAS_WEB_MCP_DEPS:
                report_rel = Path("out") / "sim-report.json"
                sim_proc = subprocess.run(
                    [
                        sys.executable, vpp_dev, "sim", str(app_rel),
                        "--call", "app_info",
                        "--arguments", "{}",
                        "--report", str(report_rel),
                    ],
                    cwd=str(ext_root),
                    capture_output=True,
                    encoding="utf-8",
                )
                self.assertEqual(sim_proc.returncode, 0, sim_proc.stdout + sim_proc.stderr)
                payload = json.loads(sim_proc.stdout)
                self.assertEqual(payload["app_id"], "ext-sample")
                self.assertFalse(payload["tool_call"]["result"]["isError"])
                self.assertTrue((ext_root / report_rel).is_file())

    def test_static_checker_catches_missing_capability(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp) / "bad-app"
            (app_dir / "device").mkdir(parents=True)
            (app_dir / "manifest.json").write_text(json.dumps({
                "spec_version": "1.0.0",
                "app_id": "bad-app",
                "version": "1.0.0",
                "components": {"device": {"target": "s100", "runtime": "python", "entry": "device/main.py", "dependencies": "device/requirements.lock"}},
                "compatibility": {"runtime_profile": "python310-s100-v1", "required_capabilities": []},
            }), encoding="utf-8")
            (app_dir / "device" / "requirements.lock").write_text("", encoding="utf-8")
            (app_dir / "device" / "main.py").write_text("async def f(robot, ctx):\n    await robot.speak('a'*32, 'hi', ctx)\n", encoding="utf-8")
            res = check_app(app_dir)
            self.assertFalse(res["ok"])
            self.assertTrue(any("tts.speak.v1" in e for e in res["errors"]))

            # An application's own device controller needs no robot power permission.
            (app_dir / "device/main.py").write_text(
                "display.system.set_power_saving(True)\n", encoding="utf-8")
            self.assertTrue(check_app(app_dir)["ok"])

            # Also verify static checker detects undeclared BEV & Depth stream calls
            (app_dir / "device" / "main.py").write_text(
                "async def f(robot, ctx):\n"
                "    async with robot.vision.open_bev_map(ctx): pass\n"
                "    async with robot.vision.open_depth(ctx): pass\n",
                encoding="utf-8",
            )
            res2 = check_app(app_dir)
            self.assertFalse(res2["ok"])
            self.assertTrue(any("perception.bev_map.v1" in e for e in res2["errors"]))
            self.assertTrue(any("perception.depth.v1" in e for e in res2["errors"]))

            # Verify static checker catches out-of-range and non-downsampleable max_hz literals
            (app_dir / "manifest.json").write_text(json.dumps({
                "spec_version": "1.0.0",
                "app_id": "bad-app",
                "version": "1.0.0",
                "components": {"device": {"target": "s100", "runtime": "python", "entry": "device/main.py", "dependencies": "device/requirements.lock"}},
                "compatibility": {
                    "runtime_profile": "python310-s100-v1",
                    "required_capabilities": [
                        "device.data.v1", "device.streams.v1",
                        "sensor.bms_state.v1", "navigation.odometry.v1",
                        "perception.bev_map.v1", "camera.left.video.h265.quarter.v1",
                    ],
                },
            }), encoding="utf-8")
            (app_dir / "device" / "main.py").write_text(
                "async def f(robot, ctx):\n"
                "    async with robot.vision.open_bev_map(ctx, max_hz=15): pass\n"
                "    async with robot.battery.watch(ctx, max_hz=20): pass\n"
                "    async with robot.odometry.watch(ctx, max_hz=0): pass\n"
                "    async with robot.streams.open('camera.left.video.h265.quarter.v1', ctx, max_hz=15): pass\n",
                encoding="utf-8",
            )
            res3 = check_app(app_dir)
            self.assertFalse(res3["ok"])
            self.assertTrue(any("perception.bev_map.v1" in e and "10 Hz" in e for e in res3["errors"]))
            self.assertTrue(any("sensor.bms_state.v1" in e and "10 Hz" in e for e in res3["errors"]))
            self.assertTrue(any("navigation.odometry.v1" in e and "invalid max_hz" in e for e in res3["errors"]))
            self.assertTrue(any("camera.left.video.h265.quarter.v1" in e and "does not support max_hz" in e for e in res3["errors"]))

            # Verify HTTP naming warning (non-'web') & root-absolute frontend path error
            (app_dir / "manifest.json").write_text(json.dumps({
                "spec_version": "1.0.0",
                "app_id": "bad-app",
                "version": "1.0.0",
                "components": {"device": {"target": "s100", "runtime": "python", "entry": "device/main.py", "dependencies": "device/requirements.lock"}},
                "services": {"ui": {"protocol": "http", "exposure": "lan"}},
                "compatibility": {
                    "runtime_profile": "python310-s100-v1",
                    "required_capabilities": ["services.http.v1"],
                },
            }), encoding="utf-8")
            (app_dir / "device" / "main.py").write_text(
                "from starlette.routing import Route\n"
                "HTML = '<script src=\"/assets/app.js\"></script><script>fetch(\"/api/status\")</script>'\n"
                "routes = [Route('/api/status', lambda r: None)]\n",
                encoding="utf-8",
            )
            res4 = check_app(app_dir)
            self.assertFalse(res4["ok"])
            self.assertTrue(any("recommended to be named 'web'" in w for w in res4["warnings"]))
            self.assertTrue(any("hardcoded root-absolute frontend URL" in e for e in res4["errors"]))

            # Relative frontend paths + service name 'web' pass cleanly with zero warnings
            (app_dir / "manifest.json").write_text(json.dumps({
                "spec_version": "1.0.0",
                "app_id": "bad-app",
                "version": "1.0.0",
                "components": {"device": {"target": "s100", "runtime": "python", "entry": "device/main.py", "dependencies": "device/requirements.lock"}},
                "services": {"web": {"protocol": "http", "exposure": "lan"}},
                "compatibility": {
                    "runtime_profile": "python310-s100-v1",
                    "required_capabilities": ["services.http.v1"],
                },
            }), encoding="utf-8")
            (app_dir / "device" / "main.py").write_text(
                "from starlette.routing import Route\n"
                "HTML = '<script src=\"./assets/app.js\"></script><script>fetch(\"./api/status\")</script>'\n"
                "routes = [Route('/api/status', lambda r: None)]\n",
                encoding="utf-8",
            )
            res5 = check_app(app_dir)
            self.assertTrue(res5["ok"], f"Expected clean HTTP app check, got: {res5}")
            self.assertEqual(res5["warnings"], [])
            self.assertEqual(res5["package_stats"]["archive_limit_bytes"], 512 * 1024 * 1024)
            self.assertEqual(res5["package_stats"]["payload_limit_bytes"], 1024 * 1024 * 1024)

    def test_static_checker_enforces_package_size_file_and_path_budgets(self):
        with tempfile.TemporaryDirectory() as tmp:
            app_dir = Path(tmp) / "budget-app"
            (app_dir / "device").mkdir(parents=True)
            (app_dir / "resources").mkdir(parents=True)
            (app_dir / "tests").mkdir(parents=True)
            (app_dir / "device" / "__pycache__").mkdir(parents=True)
            (app_dir / "manifest.json").write_text(json.dumps({
                "spec_version": "1.0.0",
                "app_id": "budget-app",
                "version": "1.0.0",
                "components": {"device": {"target": "s100", "runtime": "python", "entry": "device/main.py", "dependencies": "device/requirements.lock"}},
                "compatibility": {"runtime_profile": "python310-s100-v1", "required_capabilities": []},
            }), encoding="utf-8")
            (app_dir / "device" / "requirements.lock").write_text("", encoding="utf-8")
            (app_dir / "device" / "main.py").write_text("x = 1\n", encoding="utf-8")
            # Ignored directories should not count toward package size/files
            (app_dir / "tests" / "big_fixture.bin").write_bytes(b"z" * 10000)
            (app_dir / "device" / "__pycache__" / "main.cpython-310.pyc").write_bytes(b"p" * 10000)

            # 1. Above archive_bytes but within payload_bytes -> warning only (ok=True)
            (app_dir / "resources" / "asset.bin").write_bytes(b"a" * 1500)
            tight = PackageLimits(archive_bytes=1024, payload_bytes=4096, files=10, path_chars=64)
            res_warn = check_app(app_dir, package_limits=tight)
            self.assertTrue(res_warn["ok"], f"Expected warning-only result, got: {res_warn}")
            self.assertEqual(res_warn["package_stats"]["files"], 4)
            self.assertTrue(any(".vbot archive limit" in w for w in res_warn["warnings"]))

            # 2. Above payload_bytes -> hard error (ok=False)
            (app_dir / "resources" / "asset.bin").write_bytes(b"a" * 5000)
            res_payload = check_app(app_dir, package_limits=tight)
            self.assertFalse(res_payload["ok"])
            self.assertTrue(any("expanded payload limit" in e for e in res_payload["errors"]))

            # 3. File count & path length exceeded -> hard errors
            (app_dir / "resources" / "asset.bin").write_bytes(b"a" * 10)
            long_name = "x" * 60 + ".txt"
            (app_dir / "resources" / long_name).write_text("hi", encoding="utf-8")
            tight_files = PackageLimits(archive_bytes=1024 * 1024, payload_bytes=2 * 1024 * 1024, files=5, path_chars=40)
            res_fp = check_app(app_dir, package_limits=tight_files)
            self.assertFalse(res_fp["ok"])
            self.assertTrue(any("exceeding the .vbot limit of 5 files" in e for e in res_fp["errors"]))
            self.assertTrue(any("exceeds 40-char .vbot limit" in e for e in res_fp["errors"]))

    @unittest.skipUnless(HAS_WEB_MCP_DEPS, "Install sdk/requirements-dev.lock to run real HTTP/MCP subprocess tests")
    def test_unhealthy_http_backend_does_not_start_simulation(self):
        async def run(app):
            sim = SimAppProcess(app)
            with self.assertRaisesRegex(RuntimeError, "SERVICE_NOT_READY"):
                await sim.start()
            self.assertTrue(sim.host.audit.ready_called)
            self.assertEqual(sim.host.http_service_state("web"), "revoked")
            self.assertIsNone(sim.gateway)
            self.assertIsNotNone(sim.process.returncode)

        with tempfile.TemporaryDirectory() as directory:
            app = Path(directory) / "unhealthy"
            shutil.copytree(REPO_ROOT / "templates/device-web-app", app)
            entry = app / "device/main.py"
            source = entry.read_text(encoding="utf-8")
            entry.write_text(source.replace("return HTMLResponse(", "return HTMLResponse(status_code=503, content="),
                             encoding="utf-8")
            asyncio.run(run(app))

    @unittest.skipUnless(HAS_WEB_MCP_DEPS, "Install sdk/requirements-dev.lock to run real HTTP/MCP subprocess tests")
    def test_sim_app_process_runs_unmodified_templates(self):
        import httpx

        async def run():
            # 1. Run unmodified templates/device-web-app
            async with SimAppProcess(REPO_ROOT / "templates" / "device-web-app") as sim_web:
                self.assertTrue(sim_web.host.audit.ready_called)
                sim_web.host.device.set_battery(soc_percent=77.5)
                async with httpx.AsyncClient(timeout=5.0) as client:
                    r_idx = await client.get(sim_web.http_url() + "/")
                    self.assertEqual(r_idx.status_code, 200)
                    r_st = await client.get(sim_web.http_url() + "/api/status")
                    self.assertEqual(r_st.status_code, 200)
                    body = r_st.json()
                    self.assertEqual(body["battery_soc"], 77.5)
                    self.assertEqual(body["route_state"], "ready")

                    # Also verify through simulated :9080 reverse-proxy gateway (/apps/device-web-app/web/)
                    r_gw_idx = await client.get(sim_web.gateway_url())
                    self.assertEqual(r_gw_idx.status_code, 200)
                    r_gw_st = await client.get(sim_web.gateway_url() + "api/status")
                    self.assertEqual(r_gw_st.status_code, 200)
                    self.assertEqual(r_gw_st.json()["battery_soc"], 77.5)
                    self.assertEqual(r_gw_st.json()["route_state"], "ready")
                    await sim_web.gateway.stop()
                    state = await sim_web.host.runtime.service_state("web")
                    self.assertEqual(state.state, "revoked")

            # 2. Run unmodified templates/agent-mcp-app & call real MCP tools
            async with SimAppProcess(REPO_ROOT / "templates" / "agent-mcp-app") as sim_mcp:
                info = await sim_mcp.call_mcp_tool("app_info", {})
                self.assertFalse(info["isError"])
                self.assertEqual(info["structuredContent"]["app_id"], "agent-mcp-app")

                start = await sim_mcp.call_mcp_tool(
                    "light_start", {"red": 40, "green": 160, "blue": 255, "duration_ms": 2000}
                )
                self.assertFalse(start["isError"])
                self.assertEqual(start["structuredContent"]["state"], "running")
                self.assertTrue(any(op["method"] == "ear_light.set" for op in sim_mcp.host.audit.operations))

                stop = await sim_mcp.call_mcp_tool("light_stop", {})
                self.assertFalse(stop["isError"])
                self.assertGreaterEqual(len(sim_mcp.host.audit.cancelled_tasks), 1)

        asyncio.run(run())

    def test_sdk_source_lockfile_and_optional_release_wheels(self):
        src_dir = REPO_ROOT / "sdk" / "python" / "vbot_app_sdk"
        src_files = sorted(p.name for p in src_dir.glob("*.py"))
        self.assertIn("_transport.py", src_files)

        lock_path = REPO_ROOT / "sdk" / "requirements-dev.lock"
        lock_packages = [
            line.split("==", 1)[0].strip()
            for line in lock_path.read_text(encoding="utf-8").splitlines()
            if "==" in line and not line.lstrip().startswith("#")
        ]
        self.assertEqual(len(lock_packages), 30)

        # If binary release wheels have been downloaded locally into sdk/dist & sdk/wheels,
        # also verify byte-for-byte parity with sdk/python/vbot_app_sdk and lockfile count.
        sdk_wheel = REPO_ROOT / "sdk" / "dist" / "vbot_app_sdk-1.0.0-py3-none-any.whl"
        if sdk_wheel.is_file():
            with zipfile.ZipFile(sdk_wheel, "r") as zf:
                wheel_py = sorted(
                    Path(name).name
                    for name in zf.namelist()
                    if name.startswith("vbot_app_sdk/") and name.endswith(".py")
                )
                self.assertEqual(wheel_py, src_files)
                for name in src_files:
                    self.assertEqual(
                        zf.read(f"vbot_app_sdk/{name}"),
                        (src_dir / name).read_bytes(),
                        f"SDK wheel differs from source for {name}",
                    )

        wheels_dir = REPO_ROOT / "sdk" / "wheels"
        if wheels_dir.is_dir():
            wheel_files = sorted(wheels_dir.glob("*.whl"))
            if wheel_files:
                self.assertEqual(len(wheel_files), 30, f"Expected 30 offline wheels, found {len(wheel_files)}")

    def test_all_readmes_are_bilingual_paired(self):
        en_readmes = sorted(p for p in REPO_ROOT.rglob("README.md") if not {".git", ".venv", "runtime"}.intersection(p.relative_to(REPO_ROOT).parts))
        zh_readmes = sorted(p for p in REPO_ROOT.rglob("README.zh-CN.md") if not {".git", ".venv", "runtime"}.intersection(p.relative_to(REPO_ROOT).parts))
        self.assertGreaterEqual(len(en_readmes), 10)
        self.assertEqual(
            [p.parent for p in en_readmes],
            [p.parent for p in zh_readmes],
            "Every README.md must have a sibling README.zh-CN.md (and vice versa)",
        )

        for en_path, zh_path in zip(en_readmes, zh_readmes):
            en_text = en_path.read_text(encoding="utf-8")
            zh_text = zh_path.read_text(encoding="utf-8")
            self.assertIn("README.zh-CN.md", en_text, f"{en_path} missing link to README.zh-CN.md")
            self.assertIn("README.md", zh_text, f"{zh_path} missing link to README.md")
            zh_chars_in_zh = len(re.findall(r"[\u4e00-\u9fff]", zh_text))
            zh_chars_in_en = len(re.findall(r"[\u4e00-\u9fff]", en_text))
            self.assertGreater(zh_chars_in_zh, 10, f"{zh_path} should contain Chinese content")
            self.assertLessEqual(zh_chars_in_en, 10, f"{en_path} should remain English (found {zh_chars_in_en} CJK chars)")

        # Check paired top-level & docs companions
        for en_rel, zh_rel in (
            ("AGENTS.md", "AGENTS.zh-CN.md"),
            ("CHANGELOG.md", "CHANGELOG.zh-CN.md"),
            ("docs/compatibility.md", "docs/compatibility.zh-CN.md"),
            ("docs/tutorials/skydive-teleop-cockpit.md", "docs/tutorials/skydive-teleop-cockpit.zh-CN.md"),
        ):
            en_text = (REPO_ROOT / en_rel).read_text(encoding="utf-8")
            zh_text = (REPO_ROOT / zh_rel).read_text(encoding="utf-8")
            self.assertIn(Path(zh_rel).name, en_text)
            self.assertIn(Path(en_rel).name, zh_text)

    def test_examples_skydive_cockpit_check_pack_validate(self):
        app_dir = REPO_ROOT / "examples" / "skydive-cockpit"
        chk = check_app(app_dir)
        self.assertTrue(chk["ok"], f"skydive-cockpit check failed: {chk}")
        self.assertEqual(chk["warnings"], [])
        with tempfile.TemporaryDirectory() as tmp:
            out_vbot = Path(tmp) / "skydive-cockpit-1.0.0.vbot"
            packed = pack(app_dir, out_vbot)
            checked = validate(out_vbot)
            self.assertEqual(packed.manifest["app_id"], "skydive-cockpit")
            self.assertEqual(checked.payload_digest, packed.payload_digest)


if __name__ == "__main__":
    unittest.main()
