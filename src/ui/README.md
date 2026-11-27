# ui

The HTTP and browser side of the core: a thin FastAPI app over the bus and the store, and a single-page graph view. No business logic: it publishes to the bus and reads tables.

| File | Role |
|---|---|
| `app.py` | `create_app(bus, conn)`: messages, results, agents, SSE events, dead letters. `consume_results(bus)`: the UI is the consumer of `result.*`. |
| `external.py` | External agents: register by URL, launch as a detached process, stop, delete; list launchable types. |
| `registry.py` | `GET /registry?skill=&tag=`: live Agent Cards for A2A discovery. |
| `topology.py` | `GET /topology` (nodes and links for the graph) and the static assets. |
| `static/` | `index.html`, `graph.js` (D3), `d3.v7.min.js`. No build step. |

## API

| Method and path | Does |
|---|---|
| `GET /` | The page. |
| `POST /messages {text, reply_to?}` | Publish `request.new`; `reply_to` answers an agent's question. Returns `{message_id}`. |
| `GET /results/{message_id}` | Stored result, if any. |
| `GET /agents` | Agents with `kind`, `status`, `url`/`port` and `queued` work. |
| `POST /agents {type}` or `{goal_prompt}` | Start a core or managed agent: by type (always starts one), or planned from a goal (reuses a live agent of that type). Publishes `factory.create`. |
| `DELETE /agents/{id}` | Delete a core or managed agent: publishes `factory.delete`; the factory stops and removes it. |
| `GET /catalog` | Every agent type, running or not: home (`core` / `managed` / `add-on`), description, tags, examples, Agent Card, and its instances (up or down). Fills both launchers. |
| `GET /events?since=N` | SSE tail of the `events` table (resumes with `Last-Event-ID`). |
| `GET /dead`, `GET /dead/{id}/trace`, `POST /dead/{id}/replay`, `DELETE /dead/{id}` | Dead letters. |
| `POST /agents/external {url}` | Register a running agent by its Agent Card. |
| `GET /agents/types?detail=true` | Launchable types and their folder. |
| `POST /agents/external/launch {type, port}` | Start one as its own process and register it. |
| `POST /agents/external/{id}/stop`, `DELETE /agents/external/{id}` | Stop, or forget, an external agent. |
| `GET /registry?skill=..&tag=..` | Live Agent Cards (read from each agent's well-known URL), filtered by skill id or tag. Agents use it to find each other. |
| `GET /topology` | Graph nodes and links. |

## Run and test

```
uv run python -m src.main            # UI on http://127.0.0.1:8000 (UI_PORT)
uv run pytest tests/test_ui.py tests/test_topology.py tests/test_external.py tests/test_launch.py
```

`tests/test_topology.py` also syntax-checks the page's inline script with node.

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md).
