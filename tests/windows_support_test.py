"""Test the Windows backend on every OS and exercise the actual ZIP on Windows."""
from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "sdk/python"), str(ROOT / "tools/cli")]
from vpp_dev import check_app, pack, validate
from components import create_project
from simulator.mock_runtime import MockVppHost, SimAppProcess, SimHttpGateway
from simulator.mock_runtime.state import DEFAULT_JPEG


class LoopbackTest(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_closes_clients_even_during_backend_cleanup(self):
        closing = asyncio.Event()

        class SlowCleanup(SimHttpGateway):
            async def _handle_client(self, reader, writer):
                # Hold the handler at the await between backend and frontend cleanup.
                closing.set()
                await asyncio.Event().wait()
                writer.close()

        gateway = await SlowCleanup().start()
        reader, writer = await asyncio.open_connection(gateway.host, gateway.port)
        try:
            await asyncio.wait_for(closing.wait(), 2)
            await asyncio.wait_for(gateway.stop(), 2)
            self.assertEqual(await asyncio.wait_for(reader.read(), 2), b"")
            self.assertFalse(gateway._clients)
        finally:
            writer.close()
            await writer.wait_closed()

    async def test_independent_sessions_and_shutdown(self):
        async with MockVppHost(transport="tcp") as first, MockVppHost(transport="tcp") as second:
            ports = first.runtime.ports
            self.assertEqual(len(set(ports.values())), 8)
            self.assertTrue(set(ports.values()).isdisjoint(second.runtime.ports.values()))
            self.assertNotEqual(first.runtime.ipc_token, second.runtime.ipc_token)
            await first.runtime.ready()
            self.assertTrue(first.audit.ready_called)
            self.assertFalse(second.audit.ready_called)
            for server in first._servers:
                self.assertEqual(server.sockets[0].getsockname()[0], "127.0.0.1")
        for host in (first, second):
            self.assertFalse(host._servers)
            self.assertFalse(host._bg_tasks)

    async def test_shutdown_closes_stalled_handshake(self):
        handshake_started = asyncio.Event()

        class ObservedHost(MockVppHost):
            async def _serve_client(self, handler, reader, writer):
                handshake_started.set()
                await super()._serve_client(handler, reader, writer)

        async with ObservedHost(transport="tcp") as host:
            reader, writer = await asyncio.open_connection("127.0.0.1", host.runtime.ports["broker.sock"])
            self.addAsyncCleanup(writer.wait_closed)
            self.addCleanup(writer.close)
            # connect() can finish before accept(). Leave the accepted client waiting for its token.
            await asyncio.wait_for(handshake_started.wait(), 2)
        self.assertEqual(await asyncio.wait_for(reader.read(), 3), b"")
        self.assertFalse(host._servers)
        self.assertFalse(host._bg_tasks)

    async def test_image_stream_and_mapped_media_path(self):
        async with MockVppHost(transport="tcp") as host:
            for source in (DEFAULT_JPEG, host.data_dir / "相片 01.jpg", Path("/data/相片 01.jpg")):
                (host.data_dir / "相片 01.jpg").write_bytes(DEFAULT_JPEG)
                image = await host.robot.screen.show_image(source)
                self.assertTrue((await image.wait_shown(timeout=3)).shown)
                self.assertEqual(host.device.current_screen_image[0], DEFAULT_JPEG)
                await image.stop()
            self.assertFalse(host._staged_images)

    async def test_screen_fit_and_manual_slide_preview(self):
        caps = {"display.image.v1", "display.image.animated.v1", "display.slideshow.v1"}
        async with MockVppHost(transport="tcp", capabilities=caps) as host:
            gif = (ROOT / "simulator/fixtures/sample_anim.gif").read_bytes()
            slides = await host.robot.screen.show_slideshow(
                [DEFAULT_JPEG, gif], fit="cover", background="#aBcDeF")
            content = host.ui_snapshot()["screen"]["content"]
            self.assertEqual((content["fit"], content["background"]), ("cover", "abcdef"))
            self.assertEqual(host.device.current_screen_image, (DEFAULT_JPEG, "image/jpeg"))
            self.assertEqual((await slides.next()).index, 1)
            self.assertEqual(host.device.current_screen_image, (gif, "image/gif"))
            self.assertEqual((await slides.previous()).index, 0)
            self.assertEqual(host.device.current_screen_image, (DEFAULT_JPEG, "image/jpeg"))
            await slides.go_to(1)
            self.assertEqual(host.device.current_screen_image, (gif, "image/gif"))
            image = await host.robot.screen.show_image(DEFAULT_JPEG)
            await slides.stop()
            self.assertEqual(host.device.current_screen_image, (DEFAULT_JPEG, "image/jpeg"))
            await image.stop()
            self.assertIsNone(host.device.current_screen_image)

    async def test_bad_receipts_and_credentials(self):
        async with MockVppHost(transport="tcp") as host:
            for token in (bytes(32), bytes.fromhex(host.runtime.ipc_token)):
                reader, writer = await asyncio.open_connection("127.0.0.1", host.runtime.ports["image-input.sock"])
                try:
                    writer.write(token)
                    if token == bytes(32):
                        self.assertEqual(await asyncio.wait_for(reader.read(), 3), b"")
                        continue
                    writer.write(json.dumps(dict(size=1, sha256="bad", content_id="0"*32, index=0)).encode() + b"\nx")
                    self.assertFalse(json.loads(await asyncio.wait_for(reader.readline(), 3))["ok"])
                finally:
                    writer.close()
                    await writer.wait_closed()
            self.assertFalse(host._staged_images)

    async def test_start_failure_releases_endpoints(self):
        sim = SimAppProcess(ROOT / "templates/skill-only-app", transport="tcp")
        with self.assertRaisesRegex(RuntimeError, "no device"):
            await sim.start()
        self.assertFalse(sim.host.work_dir.exists())
        self.assertFalse(sim.host._servers)

    @unittest.skipUnless(all(importlib.util.find_spec(mod) for mod in ("httpx", "starlette", "uvicorn")),
                         "Install the Studio Web dependencies")
    async def test_workspace_origin_and_project_scope(self):
        from studio import Workspace
        import httpx
        address = "127.0.0.1:9012"
        ui = Workspace(ROOT, address)
        with self.assertRaises(ValueError):
            ui.project("../dist")
        transport = httpx.ASGITransport(app=ui.app())
        async with httpx.AsyncClient(transport=transport, base_url=f"http://{address}") as client:
            html = (await client.get("/")).text
            self.assertIn('<html lang="en">', html)
            self.assertIn('/i18n.js', html)
            self.assertIn('Build and validate', (await client.get("/i18n.js")).text)
            for query, guide in (("", "windows.md"), ("?lang=other", "windows.md"),
                                 ("?lang=zh-CN", "windows.zh-CN.md")):
                response = await client.get("/guide" + query)
                self.assertEqual(response.text, (ROOT / "docs" / guide).read_text(encoding="utf-8"))
            self.assertEqual((await client.get("/", headers={"host": "example.org"})).status_code, 403)
            self.assertEqual((await client.post("/api", json={"action": "list"})).status_code, 403)
            response = await client.post("/api", json={"action": "list"}, headers={
                "origin": f"http://{address}", "x-vpp-session": ui.token})
            self.assertEqual(response.status_code, 200)
            self.assertIsInstance(response.json(), list)


class ComponentProjectTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="Studio 组件 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_combinations_and_permissions(self):
        for components in (["agent"], ["device"], ["agent", "device"]):
            for page in (False, True):
                for tool in (False, True):
                    name = "demo_" + "_".join(components) + str(int(page)) + str(int(tool))
                    target = self.root / "apps" / name
                    with self.subTest(components=components, page=page, tool=tool):
                        if (page and "device" not in components) or (tool and len(components) != 2):
                            with self.assertRaises(ValueError):
                                create_project(target, name, components, lan_page=page, agent_tool=tool)
                            self.assertFalse(target.exists())
                            continue
                        create_project(target, name, components, lan_page=page, agent_tool=tool)
                        manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
                        self.assertEqual(set(manifest["components"]), set(components))
                        self.assertEqual((target / "device/main.py").exists(), "device" in components)
                        self.assertEqual((target / "agent").exists(), "agent" in components)
                        self.assertEqual("web" in manifest.get("services", {}), page)
                        self.assertEqual((target / "contracts/mcp-tools.json").exists(), tool)
                        self.assertEqual(bool(manifest["compatibility"]["required_capabilities"]), page)
                        report = check_app(target)
                        self.assertTrue(report["ok"], report)
                        output = self.root / (name + ".vbot")
                        self.assertEqual(pack(target, output).payload_digest, validate(output).payload_digest)
        for invalid in ([], ["device", "device"], ["web"]):
            with self.assertRaises(ValueError):
                create_project(self.root / "invalid", "demo", invalid)

    @unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("httpx", "starlette", "uvicorn", "mcp")),
                         "Install the Studio simulator dependencies")
    async def test_combined_services_and_workspace(self):
        from studio import Workspace
        import httpx
        ui = Workspace(self.root, "127.0.0.1:9012")
        for name, tool in (("combined", True), ("separate", False), ("linked", True)):
            create_project(self.root / "apps" / name, name, ["agent", "device"],
                           lan_page=name == "combined", agent_tool=tool)
        self.assertEqual([p["components"] for p in ui.projects()], [["agent", "device"]] * 3)
        async with SimAppProcess(self.root / "apps/linked", transport="tcp") as sim:
            self.assertFalse(sim.gateway)
            result = await sim.call_mcp_tool("app_info")
            self.assertEqual(result["structuredContent"]["app_id"], "linked")
        async with SimAppProcess(self.root / "apps/combined", transport="tcp") as sim:
            result = await sim.call_mcp_tool("app_info")
            self.assertEqual(result["structuredContent"]["app_id"], "combined")
            async with httpx.AsyncClient(trust_env=False) as client:
                status = await client.get(sim.gateway_url() + "api/status")
                self.assertEqual(status.json()["route_state"], "ready")
                self.assertEqual((await client.get(sim.gateway_url() + "mcp")).status_code, 404)
        async with SimAppProcess(self.root / "apps/separate", transport="tcp") as sim:
            self.assertTrue(sim.host.audit.ready_called)
            self.assertFalse(sim.gateway)
            self.assertFalse(sim.host.runtime.mcp_port)

    @unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("httpx", "starlette", "uvicorn")),
                         "Install the Studio simulator dependencies")
    async def test_workspace_restart_logs_and_tests(self):
        from studio import Workspace
        import httpx
        name = "live-demo"
        path = self.root / "apps" / name
        create_project(path, name, ["device"], lan_page=True)
        ui = Workspace(self.root, "127.0.0.1:9012")
        # Run the real CLI against isolated temporary application sources.
        ui.cli = Workspace(ROOT, ui.address).cli
        self.addAsyncCleanup(ui.close)
        entry = path / "device/main.py"
        source = entry.read_text(encoding="utf-8")
        entry.write_text(source.replace("    await runtime.ready()", '    print("first run")\n    await runtime.ready()'))
        first = await ui.action(dict(action="start", id=name))
        logs = await ui.action(dict(action="logs", id=name))
        self.assertIn("stdout  first run", logs["lines"])
        entry.write_text("invalid syntax !", encoding="utf-8")
        with self.assertRaises(ValueError):
            await ui.action(dict(action="restart", id=name))
        self.assertEqual((await ui.action(dict(action="logs", id=name)))["run_id"], logs["run_id"])
        entry.write_text(source, encoding="utf-8")
        second = await ui.action(dict(action="restart", id=name))
        self.assertEqual(first["debug"], second["debug"])
        async with httpx.AsyncClient(trust_env=False) as client:
            state = (await client.get(first["debug"] + "api/state")).json()
            self.assertNotEqual(state["run_id"], logs["run_id"])
            self.assertEqual(state["gateway_urls"]["web"], second["web"])
            self.assertEqual((await client.get(second["web"] + "api/status")).json()["route_state"], "ready")
        await ui.action(dict(action="stop", id=name))
        log = await ui.action(dict(action="logs", id=name))
        self.assertEqual(log["status"], "stopped")
        self.assertNotIn("stdout  first run", log["lines"])
        self.assertTrue(log["lines"])
        tests = path / "tests"
        tests.mkdir()
        case = tests / "test_sample.py"
        case.write_text("import unittest\nclass Smoke(unittest.TestCase):\n    def test_ok(self): pass\n")
        self.assertTrue(ui.projects()[0]["has_tests"])
        result = await ui.action(dict(action="test", id=name))
        self.assertIn("test_ok", result["report"])
        case.write_text("raise RuntimeError('failure from sample')\n")
        with self.assertRaisesRegex(ValueError, "failure from sample"):
            await ui.action(dict(action="test", id=name))
        with self.assertRaises(ValueError):
            await ui.action(dict(action="reveal", id=name, output=str(entry)))
        ui.builds[name] = {"output": str(entry)}
        with self.assertRaises(ValueError):
            ui.artifact(name)


class PackageHostTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="VPP 中文 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = self.root / "demo"
        shutil.copytree(ROOT / "templates/device-web-app", self.app)
        self.out = self.root / "应用.vbot"

    def test_external_resources_and_deterministic_payload(self):
        raw = self.root / "外部文件.bin"
        raw.write_bytes(bytes(range(256)))
        inputs = {"resources/import.bin": {"source": str(raw), "codec": "none"}}
        original = pack(self.app, self.out, resource_inputs=inputs)
        before = self.out.read_bytes()
        with self.assertRaises(FileExistsError):
            pack(self.app, self.out, resource_inputs=inputs)
        pack(self.app, self.out, overwrite=True, resource_inputs=inputs)
        self.assertEqual(self.out.read_bytes(), before)
        packed = pack(self.app, self.out, overwrite=True, resource_inputs=inputs, resource_compression="zip")
        self.assertEqual(original.payload_digest, packed.payload_digest)
        self.assertEqual(validate(self.out).payload_digest, packed.payload_digest)

    def test_no_clobber_on_failed_build_and_target_syntax(self):
        cli = [sys.executable, str(ROOT / "tools/cli/vpp_dev.py")]
        subprocess.run(cli + ["build", str(self.app), "--output", str(self.out)], check=True, capture_output=True)
        before = self.out.read_bytes()
        (self.app / "device/main.py").write_text("type Alias = int\n", encoding="utf-8")
        self.assertFalse(check_app(self.app)["ok"])
        (self.app / "device/requirements.lock").write_text("unsupported==1\n", encoding="utf-8")
        result = subprocess.run(cli + ["pack-app", str(self.app), "--output", str(self.out)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.out.read_bytes(), before)

    def test_linked_inputs_are_rejected(self):
        outside = self.root / "outside"
        outside.write_bytes(b"outside")
        link = self.app / "resources/link"
        if sys.platform == "win32":
            # Directory junctions require no Developer Mode or elevated privileges.
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(self.app / "device")],
                           check=True, capture_output=True)
        else:
            link.symlink_to(outside)
        with self.assertRaises((ValueError, OSError)):
            pack(self.app, self.out)
        self.assertFalse(self.out.exists())

    def test_windows_lock_and_sdk(self):
        lock = (ROOT / "sdk/requirements-win-amd64.lock").read_text(encoding="utf-8")
        self.assertIn("pywin32==", lock)
        self.assertIn("tzdata==", lock)
        for item in lock.splitlines():
            if item and not item.startswith("#"):
                self.assertRegex(item, r"^[\w-]+==\S+ --hash=sha256:[0-9a-f]{64}$")
        if (ROOT / "runtime/runtime-manifest.json").is_file():
            self.assertEqual(sys.platform, "win32")
            self.assertEqual(sys.version_info[:2], (3, 13))
            for agent in (".agents", ".claude"):
                for path in (ROOT / "skills").glob("*/SKILL.md"):
                    self.assertEqual(path.read_bytes(), (ROOT / agent / path.relative_to(ROOT)).read_bytes())
            shutil.copyfile(ROOT / "simulator/fixtures/sample_16k_mono.wav", self.app / "resources/sample.wav")
            for codec in ("flac", "zstd"):
                pack(self.app, self.out, overwrite=True, resource_compression=codec)
                with zipfile.ZipFile(self.out) as archive:
                    self.assertIn(codec, {x["codec"] for x in json.loads(archive.read("envelope.json"))["resources"]})
                validate(self.out)
