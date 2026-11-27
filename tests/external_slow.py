"""Test helper: the external funds agent, but its first run sleeps inside the skill (so a test can kill it mid-request)."""
import asyncio
import os
import sys
from src.agents.internal import funds
from src.agents.external.__main__ import main
real = funds.run
async def slow(text):
    marker = os.environ["SLOW_MARKER"]
    if not os.path.exists(marker):
        open(marker, "w").close()
        await asyncio.sleep(60)
    return await real(text)
funds.run = slow
main(sys.argv[1:])
