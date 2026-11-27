# A2A Demo System

A small Agent-to-Agent (A2A) system: a web UI, a message bus, an orchestrator, and a factory that spawns mock agents on demand. Messages survive errors and restarts. Design: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). What travels on the bus vs. over A2A, with real captured messages: [docs/A2A-AND-THE-BUS.md](docs/A2A-AND-THE-BUS.md). Diagrams: [docs/diagrams/](docs/diagrams/README.md). Checklist: [docs/PLAN.md](docs/PLAN.md).

## What it looks like

One request, end to end: "add 5 to tom" enters the bus, the planner picks `funds`, `funds` calls `notifier` directly over A2A, and the result returns.

![Messages moving through the live system graph](docs/images/flow.gif)

| Stage | Frame |
|---|---|
| The system at rest: producers above the bus, agents below | ![at rest](docs/images/00-system-at-rest.png) |
| The request enters the bus | ![request](docs/images/01-request-enters-bus.png) |
| The planner picks an agent (Laya first, OpenAI when Laya is unsure) | ![planner](docs/images/02-planner-picks-agent.png) |
| Agent to agent: `funds` calls `notifier` over A2A, not over the bus | ![a2a](docs/images/03-agent-to-agent-funds-notifier.png) |
| The result returns to the UI | ![result](docs/images/04-result-returns.png) |
| No agent fits ("paint the moon"): a red dot, and the message goes to the dead letters | ![dead letter](docs/images/05-dead-letter.png) |

Regenerate with the app running: `uv run --with playwright python scripts/screenshots.py` (needs ffmpeg for the GIF).

## Setup

Requires [uv](https://docs.astral.sh/uv/) (Python 3.12).

```
uv sync
```

## Run

```
uv run python -m src.main
```

Open http://localhost:8000 (`UI_PORT` changes the port). State is stored in `./a2a.db` (`A2A_DB` changes the path).

## Test

```
uv run pytest                                  # everything
uv run pytest src/agents/internal/funds        # one agent, as its own project
```

## Message bus backend

`BUS_BACKEND` selects the bus. SQLite is the default and is easier to debug. Redis Streams is the swap-in.

```
BUS_BACKEND=sqlite uv run python -m src.main   # default
docker compose up -d redis                     # Redis with AOF, appendfsync always
BUS_BACKEND=redis uv run python -m src.main    # REDIS_URL defaults to redis://localhost:6379
```

Other settings are in `src/config.py`: `MAX_RETRIES`, `BACKOFF_BASE`, `VISIBILITY_TIMEOUT`, `AGENT_BASE_PORT`, `EXTERNAL_PARK_TTL`, `EXTERNAL_PARK_RETRY`.

If port 6379 is already taken (for example by a container named `a2a-reboot-redis`, which the tests can use as is), run compose on another port: `REDIS_PORT=6380 docker compose up -d redis` and set `REDIS_URL=redis://localhost:6380`. Only one Redis is needed; do not stop a running one just to start the compose one.

## Directory tour

Every layer folder below has its own README, ARCHITECTURE, OPERATIONS and SECURITY documents.

| Path | Role | Requirement |
|---|---|---|
| `src/ui/` | FastAPI app and `static/index.html` | 1. Top-level UI |
| `src/a2a_layer/` | A2A agent card, server and client (the only code that imports the SDK) | 2. A2A protocol |
| `src/bus/` | Bus interface, topics, SQLite and Redis backends | 2/3. Agentic messaging |
| `src/orchestrator/` | `router.py` and `delivery.py` (LangGraphs), `planner/` (Laya), `graph.py` | 3. Orchestrator |
| `src/factory/` | `AgentSpec`, spawn, stop, restore and respawn agents | 4. Task factory |
| `src/agents/` | Mock agent plug-ins, each its own project with tests and README, ARCHITECTURE, OPERATIONS and SECURITY docs ([src/agents/README.md](src/agents/README.md); outside the core) | 4. Mock skills |
| `src/store/` | SQLite schema and message state | 5. Sad paths, reboot persistence |
| `src/config.py`, `src/main.py` | Settings and the single entry point | |
| `tests/` | Unit, sad-path and agent tests | 5. Verification |
| `docs/` | Architecture, plan, demo output; Mermaid system diagrams in [docs/diagrams/](docs/diagrams/README.md) | |
| `scripts/` | Demo scripts | |

## Demo script

1. Ask "price of milk". No agent exists, so the factory spawns one and the answer returns.
2. Ask it to route a call. A second agent appears.
3. Add and remove funds.
4. Trigger the error skill. Watch the retry, then the dead letter. Replay it.
5. Kill the server mid-queue, restart, and show the messages complete.
6. Set `BUS_BACKEND=redis`, restart, and repeat step 5. Same behavior, different bus. Discuss the `appendfsync` trade-off here.

7. Open the system graph. Click the orchestrator node to see its steps light up during a request.
8. In the UI, Agents panel: pick a type, set a port, click Launch. The agent starts as a detached process (log in `runtime/<type>-<port>.log`), registers itself and shows as a dashed-border node in the graph. Click Stop on its row: the node turns grey (DOWN). Send messages and watch the queue badge climb, then Launch again on the same port and watch it drain. Stop only works for agents the core launched; one started from the CLI must be stopped where it was started (409). API: `POST /agents/external/launch {type, port}`, `POST /agents/external/<id>/stop`. The CLI route still works:
   Start an external agent from a terminal: `uv run python -m src.agents.external funds --port 9300`, register it with `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9300"}'`. Stop it, send messages, watch the queue badge climb and the node turn grey (DOWN). Restart it and watch the queue drain.

Routing uses the Laya planner by default (`PLANNER=laya`, `LAYA_URL` defaults to `http://127.0.0.1:9931/v1/systemone`). Agents declare `EXAMPLES` that travel in their Agent Card and drive the routing question; `LAYA_VARIANT` picks the question style (default `ED`: the examples are the options, plus per-type confidence floors; comparison in `docs/routing-eval.md`). `PLANNER=openai` uses an OpenAI-compatible server; tests use `PLANNER=stub`.

Scripts are in [scripts/](scripts/). Real captured messages of one request are in [docs/A2A-AND-THE-BUS.md](docs/A2A-AND-THE-BUS.md).
