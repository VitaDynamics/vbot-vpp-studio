"""Optional browser acceptance. Run explicitly, outside the default app test pattern."""
from pathlib import Path
import unittest

from playwright.async_api import async_playwright, expect
from simulator.mock_runtime import SimAppProcess


class BatteryBrowser(unittest.IsolatedAsyncioTestCase):
    async def test_open_page_tracks_battery_without_reloading(self):
        async with SimAppProcess(Path(__file__).resolve().parents[1]) as sim, async_playwright() as pw:
            browser = await pw.chromium.launch()
            try:
                page = await browser.new_page(viewport={"width": 390, "height": 844})
                sim.host.device.set_battery(soc_percent=82)
                base = sim.gateway_url("web")
                await page.goto(base)
                output = page.locator("output")
                await expect(output).to_have_text("82%")
                async with page.expect_response(base + "api/status", timeout=15000) as update:
                    sim.host.device.set_battery(soc_percent=17)
                response = await update.value
                self.assertEqual(response.status, 200)
                self.assertEqual((await response.json())["battery_soc"], 17)
                await expect(output).to_have_text("17%", timeout=10000)
            finally:
                await browser.close()
