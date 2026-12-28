"""Local scheduling, read-only sensor gating and explicit power requests."""
import asyncio
from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def local_now() -> datetime:
    """Use device local time. No manifest capability is needed."""
    return datetime.now().astimezone()


def city_now(city: str) -> datetime:
    """Use an IANA zone when the schedule belongs to a specific city."""
    return datetime.now(timezone.utc).astimezone(ZoneInfo(city))


async def monitor_power(robot, on_change):
    async def finish(frame, previous):
        frame.cancel()
        try:
            if previous is not None:
                await on_change(None)
        finally:
            await asyncio.gather(frame, return_exceptions=True)

    while True:
        previous = None
        async with robot.system.watch_power_saving() as states:
            try:
                while True:
                    # Keep cancellation with the monitor even if a frame arrives at the same time.
                    frame = asyncio.create_task(anext(states))
                    done, _ = await asyncio.wait({frame}, timeout=3)
                    if not done:
                        break
                    saving = frame.result()
                    if saving != previous:
                        previous = saving
                        await on_change(saving)
            finally:
                closing = asyncio.create_task(finish(frame, previous))
                try:
                    await asyncio.shield(closing)
                except asyncio.CancelledError:
                    await closing
                    raise


async def request_power_change(robot, enabled: bool) -> None:
    """Call only on explicit operator request. Entry may cause automatic lie-down."""
    await robot.system.set_power_saving(enabled)
    # Acceptance is asynchronous. Confirm via a fresh subscription. Never resend on timeout.
