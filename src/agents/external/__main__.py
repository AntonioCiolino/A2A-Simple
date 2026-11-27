"""Run one agent type (internal or external) as an A2A server in its own process: `uv run python -m src.agents.external <type> --port N`.
Once it is serving, it registers itself with the core (POST $CORE_URL/agents/external with its own URL), retrying while
the core is down, so an add-on started from the command line is discoverable without a manual step.
`--no-register` or A2A_REGISTER=0 skips that (the tests do, so they never touch a running core)."""
import argparse
import asyncio
import os
import sys
import httpx
import uvicorn
from src import config
from src.a2a_layer.server import build_app
from src.agents import launchable_agent_types
from src.factory.spec import AgentSpec

REGISTER_TRIES, REGISTER_EVERY = 30, 2.0  # about a minute of retries while the core is not up yet


async def register_with_core(url: str, core_url: str, tries: int = REGISTER_TRIES, every: float = REGISTER_EVERY) -> bool:
    """POST our URL to the core's registration endpoint. Idempotent there (one row per URL). True once accepted."""
    for _ in range(tries):
        try:
            async with httpx.AsyncClient(timeout=5) as http:
                r = await http.post(core_url + "/agents/external", json={"url": url})
            if r.status_code == 200:
                print(f"registered {url} with the core at {core_url} as {r.json().get('agent_id')}", file=sys.stderr)
                return True
            print(f"core refused registration ({r.status_code}): {r.text[:200]}", file=sys.stderr)
            return False  # the core answered: retrying will not change its mind
        except httpx.HTTPError:
            await asyncio.sleep(every)  # core not up yet
    print(f"could not reach the core at {core_url}; register later with POST /agents/external", file=sys.stderr)
    return False


async def serve(app, host: str, port: int, register: bool) -> None:
    server = uvicorn.Server(uvicorn.Config(app, host=host, port=port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    while not server.started and not task.done():
        await asyncio.sleep(0.05)
    if register and server.started:
        asyncio.create_task(register_with_core(f"http://{host}:{port}", config.CORE_URL))
    await task


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("type")
    ap.add_argument("--port", type=int, default=9300)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--no-register", action="store_true", help="do not register with the core at CORE_URL")
    args = ap.parse_args(argv)
    types = {t.NAME: t for t in launchable_agent_types()}
    if args.type not in types:
        ap.error(f"unknown agent type '{args.type}', choose from: {', '.join(sorted(types))}")
    skill = types[args.type]
    spec = AgentSpec(f"external-{skill.NAME}", skill.DESCRIPTION, [skill.NAME])
    app = build_app(spec, [skill], f"http://{args.host}:{args.port}", config.DB_PATH)
    register = not args.no_register and os.getenv("A2A_REGISTER", "1") == "1"
    asyncio.run(serve(app, args.host, args.port, register))


if __name__ == "__main__":
    main()
