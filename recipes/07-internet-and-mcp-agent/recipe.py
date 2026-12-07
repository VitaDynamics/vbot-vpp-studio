"""Recipe 07: Check runtime network authorization and call external HTTPS APIs with fallback."""
import httpx
from vbot_app_sdk import Runtime


async def fetch_with_fallback(runtime: Runtime, url: str) -> dict:
    net = runtime.capabilities.get("network", {})
    if not net.get("effective", False):
        return {"online": False, "reason": net.get("reason", "NOT_DECLARED"), "data": None}
    async with httpx.AsyncClient(timeout=5.0, verify=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        return {"online": True, "status": resp.status_code, "data": resp.json()}
