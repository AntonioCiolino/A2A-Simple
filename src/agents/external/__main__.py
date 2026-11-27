"""Run one agent type (internal or external) as an A2A server in its own process: `uv run python -m src.agents.external <type> --port N`."""
import argparse
import uvicorn
from src import config
from src.a2a_layer.server import build_app
from src.agents import launchable_agent_types
from src.factory.spec import AgentSpec
def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("type")
    ap.add_argument("--port", type=int, default=9300)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)
    types = {t.NAME: t for t in launchable_agent_types()}
    if args.type not in types:
        ap.error(f"unknown agent type '{args.type}', choose from: {', '.join(sorted(types))}")
    skill = types[args.type]
    spec = AgentSpec(f"external-{skill.NAME}", skill.DESCRIPTION, [skill.NAME])
    app = build_app(spec, [skill], f"http://{args.host}:{args.port}", config.DB_PATH)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
if __name__ == "__main__":
    main()
