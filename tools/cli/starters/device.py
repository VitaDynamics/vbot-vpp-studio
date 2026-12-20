"""Entry point for a Device component."""
import asyncio

from vbot_app_sdk import Runtime


async def main():
    runtime = Runtime.from_env()
    # Initialize your hardware readers here, then signal readiness.
    await runtime.ready()
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
