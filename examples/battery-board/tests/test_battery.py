import unittest
from pathlib import Path

import httpx

from simulator.mock_runtime import SimAppProcess


class BatteryBoard(unittest.IsolatedAsyncioTestCase):
    async def test_readings_follow_battery(self):
        async with SimAppProcess(Path(__file__).resolve().parents[1]) as sim:
            async with httpx.AsyncClient(trust_env=False) as client:
                url = sim.gateway_url("web")
                for soc in (82, 17):
                    sim.host.device.set_battery(soc_percent=soc)
                    page = await client.get(url)
                    self.assertEqual(page.status_code, 200)
                    self.assertIn(f"<output>{soc}%</output>", page.text)
                    self.assertIn('fetch("./api/status"', page.text)
                    self.assertEqual((await client.get(url + "api/status")).json()["battery_soc"], soc)
