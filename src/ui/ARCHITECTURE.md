# ui: architecture

## Server

- **Writes go through the bus.** `POST /messages` and `POST /agents` only publish (`request.new`, `factory.create`). Replay and delete of dead letters call the bus API.
- **Reads come from the store.** Agents, results, dead letters and traces are table reads; `queued` per agent comes from `bus.queued`.
- **Results.** `consume_results` subscribes `result.*` (group `ui`) and acks each one. The browser already received it as a publish event over SSE.
- **Live feed.** `GET /events` streams the `events` table as server-sent events, every 0.5 s, with ids so a reconnecting browser resumes where it stopped.
- **External agents** (`external.py`):
  - Register: fetch and validate the Agent Card (name plus a non-empty list of skills with string ids), then store one row per URL.
  - Launch: validate type and port (1024-65535, free), start `python -m src.agents.external <type> --port N` in its own session (outside the core's supervision), write `runtime/<type>-<port>.log` and `runtime/<port>.pid`, wait up to about 10 s for the card, register.
  - Stop: only a process the core launched (pidfile present and still a `src.agents.external` process); SIGTERM the group, SIGKILL after 5 s. A CLI-started agent gets 409. Stop on an already stopped agent succeeds.
  - Delete: stop it if the core launched it, then remove the row.

## Catalog vs registry

- `GET /catalog` enumerates what **could** run: every agent type in the code, with the card built from the code and every instance (up or down). The UI's two launchers (Start a core agent, Launch an add-on) and the All agent types list come from it.
- `GET /registry` lists what **is** running and reachable: live cards read over HTTP, for agents to discover each other.

## Registry

`GET /registry` reads the card of every agent marked up from its own `/.well-known/agent-card.json` (1 s timeout, concurrently), drops unreachable ones, and filters by `skill` (skill id) or `tag` (skill tags). It returns `{"agents": [card, ...]}`, standard Agent Cards, so a caller needs nothing but A2A to use the result.

## Browser

`index.html` plus `graph.js` (D3 v7, no build). The graph shows the bus as a horizontal bar with the UI, orchestrator and factory above it and agents below. Message dots follow every real hop (UI -> bus -> orchestrator -> bus -> agent and back), labelled and in sequence. Clicking the orchestrator expands its router and delivery steps, with the planners hanging off `plan`. Side panels (opened from the left nav): agents, launch, dead letters with trace, replies. History loaded at page start is not animated.

## Dependencies

FastAPI, Starlette, httpx, bus, store, `src/agents` registry, D3 (vendored).
