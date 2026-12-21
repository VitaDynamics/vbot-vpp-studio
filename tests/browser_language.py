"""Exercise the two real Studio pages in Chromium, using an isolated workspace."""
import asyncio
from pathlib import Path
import shutil
import socket
import sys
import tempfile

from playwright.async_api import async_playwright, expect
import uvicorn

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/cli")]
from studio import Workspace


async def check_language(browser, url):
    page = await browser.new_page(locale="zh-CN")
    errors = []
    page.context.on("weberror", lambda error: errors.append(str(error.error)))
    await page.goto(url)
    await expect(page.locator("html")).to_have_attribute("lang", "en")
    await expect(page.locator("#diagnose")).to_have_text("Diagnostics")
    await expect(page.locator("#guide")).to_have_attribute("href", "/guide?lang=en")
    name = page.locator("#form [name=id]")
    await name.fill("language-demo")
    await page.select_option("#language", "zh-CN")
    await expect(name).to_have_value("language-demo")
    await expect(page.locator("#diagnose")).to_have_text("环境诊断")
    await expect(page.locator("#guide")).to_have_attribute("href", "/guide?lang=zh-CN")
    await page.locator("#form .primary").click()
    await expect(page.get_by_role("button", name="打包校验")).to_be_visible()
    await page.get_by_role("button", name="启动仿真").click()
    async with page.expect_popup() as opened:
        await page.locator("article a.primary").click()
    debugger = await opened.value
    # The debugger is on a different loopback port, like a new Studio session.
    await expect(debugger.locator("#connection")).to_have_text("仿真已连接")
    await expect(debugger.locator("#report")).to_have_attribute("aria-label", "导出报告")
    await debugger.locator('[data-action="touch"]').click()
    await expect(debugger.locator("#timeline")).to_contain_text("摸头")
    await debugger.locator("#pause").click()
    await debugger.locator("#asr").fill("你好 Studio")
    await page.reload()
    await expect(page.locator("#language")).to_have_value("zh-CN")
    await debugger.select_option("#language", "en")
    await expect(debugger.locator("#timeline")).to_contain_text("Head tap")
    await expect(debugger.locator("#asr")).to_have_value("你好 Studio")
    await expect(debugger.locator("#pause")).to_have_attribute("aria-label", "Resume scrolling")
    await expect(debugger.locator("#connection")).to_have_text("Connected")
    await expect(debugger.locator("#report")).to_have_attribute("aria-label", "Export report")
    await page.reload()
    await expect(page.get_by_role("button", name="Build and validate")).to_be_visible()
    await page.get_by_role("button", name="Stop", exact=True).click()
    await expect(page.get_by_role("button", name="Simulate", exact=True)).to_be_visible()
    if errors:
        raise AssertionError(errors)


async def main():
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        root = Path(tmp)
        for folder in ("tools", "simulator", "sdk", "catalog", "schemas", "templates"):
            shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        sock.bind(("127.0.0.1", 0))
        ui = Workspace(root, f"127.0.0.1:{sock.getsockname()[1]}")
        server = uvicorn.Server(uvicorn.Config(ui.app(), log_level="warning"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch()
                try:
                    while not server.started and not task.done():
                        await asyncio.sleep(0.05)
                    await check_language(browser, f"http://{ui.address}/")
                finally:
                    await browser.close()
        finally:
            server.should_exit = True
            await task
            await ui.close()


if __name__ == "__main__":
    asyncio.run(main())
