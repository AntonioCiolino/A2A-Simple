# Architecture

Goal: a small A2A system a person can explain on one slide. Each requirement maps to one directory.

## Requirement map

| # | Requirement | Directory | Responsibility |
|---|-------------|-----------|----------------|
| 1 | Top-level UI | `src/ui/` | Browser page plus a thin HTTP/SSE API. Sends user messages in, streams every event out. No business logic. |
| 2 | A2A protocol and messaging | `src/a2a_layer/` | The only code that touches `a2a-sdk`. Builds agent servers and cards, and sends messages to agents. |
| 3 | Orchestrator | `src/orchestrator/` | Subscribes to user requests on the bus, picks an agent, publishes a work message for it, tracks the result. |
| 3b | Message bus | `src/bus/` | Durable publish/subscribe between our own components (UI, orchestrator, factory, delivery workers). Owns ack, retry, dead-letter. |
| 4 | Task factory | `src/factory/` | Creates agents from a spec (name, goal prompt, skills). Starts and stops them. |
| 4 | Agents (mock plug-ins) | `src/agents/` | Outside the A2A Simple core. Each agent is its own small system behind an A2A endpoint; its internals are documented in its own `README.md`, not here. This repo owns only the contract it plugs into (below). |
| 5 | Sad path and persistence | `src/store/` | SQLite: agents, bus log, events. Survives reboot. |

```
src/
  main.py            # boots store, factory, orchestrator, UI
  config.py          # ports, db path, retry limits
  ui/                # (1) app.py, topology.py, external.py, static/ (index.html, graph.js, vendored d3)
  a2a_layer/         # (2) server.py, client.py, card.py
  bus/               # (3b) bus.py (interface), sqlite_bus.py (default), redis_bus.py (swap-in), topics.py
  orchestrator/      # (3) router.py, delivery.py (LangGraph), graph.py, planner/
  factory/           # (4) factory.py, spec.py
  agents/            # (4) mock agents, one package each (see each README.md for what it does)
  store/             # (5) db.py, schema.sql
tests/               # one test file per directory above
docs/                # this file, PLAN.md
```

## Runtime picture

```
 Browser UI ──HTTP──► ui.app ──publish──► [ BUS ] topic request.new
                                             │ subscribe
                                  orchestrator.router ──publish──► [ BUS ] work.<agent>  (or factory.create)
                                                                      │ subscribe
                                  orchestrator.delivery ──A2A──► Agent (A2A server, runs agent type)
                                             │                         │
                                             └──publish result.<id>◄───┘
 factory ◄── subscribes factory.create, spawns Agent from AgentSpec, publishes agent.up
 ui.app  ◄── subscribes result.* and event.*  ──SSE──► Browser
```

Two layers, kept separate on purpose:
- **Bus** carries messages *between our components*. It is internal, durable, and swappable.
- **A2A** carries messages *to and from agents*. It is the open protocol and stays the only way an agent is spoken to.

Every message that passes through the bus is also visible as an event. The UI reads those through SSE, so the crowd sees the same messages the system sees.

## Message bus (`src/bus/`)

Interface, about five methods: `publish(topic, payload, key=None)`, `subscribe(topic_pattern, handler, group)`, `ack(msg_id)`, `nack(msg_id, error, retryable)`, `replay_dead(msg_id)`.

- **Implementation:** SQLite table `bus_messages` plus an in-process `asyncio` wakeup so delivery is immediate, with a slow poll as a safety net. About 100 lines.
- **Semantics:** at-least-once. A message is stored before `publish` returns. A subscriber must `ack`. An unacked message is redelivered after a visibility timeout.
- **Topics:** `request.new`, `work.<agent_id>`, `result.<task_id>`, `factory.create`, `agent.up`, `agent.down`, `event.*`. Wildcard `*` on the last segment.
- **Two backends behind one interface, chosen by `BUS_BACKEND=sqlite|redis`:**
  - `sqlite_bus.py` (default): easiest to debug. You can open the file and read every message, state and error with plain SQL. No extra process.
  - `redis_bus.py` (swap-in): Redis Streams. `publish` = `XADD`, consumer groups = `XREADGROUP`, ack = `XACK`, redelivery of unacked = `XAUTOCLAIM`. Attempt counts and the dead-letter stream (`dead.<topic>`) are written by our code, since Redis has none built in.
- **Redis persistence is required, not optional.** The compose file starts Redis with `--appendonly yes --appendfsync always`, so an acknowledged publish survives a crash. Trade-off to discuss in the demo: `always` is slower than the default `everysec`, which can lose about a second of messages.
- **Same tests, both backends.** One bus test suite is parametrized over both. The reboot test runs against each. This is what makes "swap the bus" a live demo step instead of a claim.
- **Swapping the bus does not touch callers.** Orchestrator, factory, delivery and UI only import the interface.

## Key decisions

1. **Protocol: official `a2a-sdk` (Python).** Each agent is a real A2A server with an Agent Card at `/.well-known/agent-card.json`. The orchestrator is a real A2A client. We write no protocol code ourselves.
2. **Agents run in one process, one port each.** The factory starts each agent as an `asyncio` uvicorn server on its own port. This is real HTTP A2A traffic but trivial to run on a laptop. A subprocess mode is a later option and does not change the interfaces.
3. **Agent behavior = `AgentSpec`.** `AgentSpec(name, goal_prompt, skills[])`, where `skills` lists agent-type names. The router picks the type with a planner (`src/orchestrator/planner/`, `PLANNER=laya|openai|stub`) that sees each type's description and example requests from its Agent Card (`EXAMPLES`, published in the skill's `examples`; see `docs/routing-eval.md`); there is no keyword matching. Single hop: one agent per request. The factory gets the planned type in `factory.create`.
4. **Agent contract.** A2A Simple is the orchestration, routing and messaging layer. It sees an agent only as an A2A endpoint with an Agent Card. The mock agents here are plug-ins: a package exposing `run(input: str) -> str` plus a name and a description. What an agent does inside is its own concern and its own README. The only agent-level behaviors the core relies on are: a stable `message_id` is idempotent, and errors are marked retryable or fatal.
5. **LangGraph only inside `src/orchestrator/`.** Router and delivery are each a small LangGraph (`docs/orchestrator-graph.md`). The bus is the only source of truth: one graph run per bus message, no checkpointer, ack/nack/park after the run; retry, backoff and dead-letter stay in the bus. Each node publishes `event.orchestrator.step`.
6. **SQLite for all durable state** via the stdlib `sqlite3`. The default bus is a SQLite-backed module; Redis Streams is the optional second backend. No ORM.

## Sad path and persistence (requirement 5)

Rule: the bus writes a message to SQLite **before** `publish` returns, and it is only marked `done` after the subscriber acks.

Message states: `pending → in_flight → done | dead`. A failed attempt goes back to `pending` with `attempts + 1` and a `not_before` time.

| Failure | Behavior |
|---------|----------|
| Agent returns an error (the "throw an error" agent type) | Task result is `failed` with the reason. Retried up to `MAX_RETRIES` with backoff only if the error is marked retryable. Otherwise goes to `dead`. |
| Agent unreachable or times out | Retry with exponential backoff. Factory health check respawns the agent. After `MAX_RETRIES` the message becomes `dead` (dead-letter), visible in the UI with a "replay" button. |
| No agent matches the request | Orchestrator asks the factory to create one. If it cannot, message is `dead` with reason `no_route`. |
| Duplicate delivery after retry | Message has a stable `message_id`. Agents and the store treat a repeated id as idempotent: the stored result is returned. Delivery is at-least-once, effects are applied once. |
| Process killed or machine reboots | On boot: factory re-creates every agent in the `agents` table, then the bus resets `in_flight` to `pending` and subscribers resume. Nothing is lost. |

Tables: `agents(id, spec_json, port, status)`, `bus_messages(id, topic, key, payload, state, attempts, not_before, last_error, created_at, updated_at)`, `events(id, ts, kind, ref_id, body)`. Agents keep their own tables (e.g. `queue_items`, `funds`); they are not core.

## External agents (outside the run path)

An agent can run in its own process and be registered by URL. The core never starts or stops it, so stopping it proves the core is resilient. `agents.kind` is `managed` (factory-owned, respawned) or `external` (health-checked only).

While an external agent is down its messages are parked on the bus: state `pending`, no attempt consumed, released on recovery. They go dead only on a fatal agent error or when the park TTL expires. The UI shows a per-agent queue depth so the backlog is visible.

Registration is `POST /agents/external {url}`: the core fetches the Agent Card, rejects anything that is not an A2A card with 400, and stores the agent with `kind=external` and its `url`. The agent runs with `uv run python -m src.agents.external <agent_type> --port 9300`. `GET /agents` returns `kind`, `status` and `queued` (messages parked for that agent). Parked messages are released by the park timer in delivery (`EXTERNAL_PARK_RETRY`) once the agent answers again; order is not strictly FIFO (see `docs/TODO.md`).

Launch from the UI: `POST /agents/external/launch {type, port}` validates the type against the agent registry and the port (1024-65535, not in use), spawns the runner with `start_new_session=True` (own process group, so it survives a core restart and is outside the core's supervision), writes stdout/stderr to `runtime/<type>-<port>.log` and the pid to `runtime/<port>.pid` (`runtime/` sits next to the DB and is gitignored), waits for the Agent Card and registers by URL as above. Launching again on the same URL reuses the same agent row. `POST /agents/external/{id}/stop` reads the pidfile, checks the pid is still a `src.agents.external` process, and kills that process group, then marks the agent `down`. With no pidfile (agent started from the CLI) it returns 409. `GET /agents/types` feeds the UI select.
## A2A protocol alignment (`src/a2a_layer/`)
Agents speak A2A ([specification](https://a2a-protocol.org/latest/specification/)); only `src/a2a_layer/` touches the SDK. How a skill's `run()` ends maps onto the spec's task states, and the orchestrator treats them as the spec intends:

| Skill outcome | A2A task | Bus / UI |
|---|---|---|
| returns text | `TASK_STATE_COMPLETED`, the text as an artifact named `result` | result `done` |
| raises `Rejected` (outside its feature set) | `TASK_STATE_REJECTED` with the reason in the status message | result `rejected`: an answer, acked, never a dead letter |
| raises `NeedsInput` (one detail missing) | `TASK_STATE_INPUT_REQUIRED` with the question | result `input_required`; the UI's Reply sends `reply_to`, the router skips planning and sends the answer to the same agent with the same `taskId` and `contextId` (multi-turn). A second answer that still misses the detail is `REJECTED` |
| raises `AgentError` | `TASK_STATE_FAILED`; retryability in the status message metadata under the retry extension | retry with backoff, then dead letter |
| transport error / timeout | (no task) | managed: retry, then dead; external: parked until the agent is back |

The spec has no field for whether a failed task may be retried, so every Agent Card declares an extension under `capabilities.extensions` (`RETRY_EXTENSION` in `card.py`, `required: false`): failed tasks carry `{"<uri>": {"retryable": bool}}` in the status message metadata. Clients that do not know it still see a normal failed task; ours read the metadata, and fall back to the older `retryable:` / `fatal:` text prefix for agents that do not declare the extension. Protocol errors (bad request, unknown task) stay JSON-RPC errors from the SDK. Tests: `tests/test_protocol.py`.

## Planner and orchestrator graph
The router asks a `Planner` (`LayaPlanner` default: one `choice` question whose options are the agents' example requests, plus a `none` option and per-type confidence floors, variant ED; `OpenAICompatPlanner`, `StubPlanner` for tests) which agent type fits the text. If the planner is unreachable the request is parked on the bus, never dead; if it returns no type the message is dead with `no_route`. Router and delivery are LangGraphs; see `docs/orchestrator-graph.md` for the Mermaid drawing.
## Single source of truth
The bus (with SQLite `events`) is the only state. LangGraph holds no state between runs (no checkpointer); each run handles one bus message, and the bus operation (ack, nack, park) happens after the run. The UI graph reads `/topology` for nodes and the SSE `events` feed for dots and `event.orchestrator.step` highlights. Clicking the orchestrator node in the graph expands its steps as a sub-graph; the active step is highlighted from those step events.
## Out of scope for the first version

Auth, an external broker as the default (Redis is an optional backend; NATS/Kafka are not planned), real LLM calls, multi-process agents, multi-node deployment, real grocery/telephony/payment integrations, UI styling. The UI is a plain page with a message box, an agent list, a live event log and a dead-letter list.

## Size budget

Target about 800 lines of Python in `src/` and one HTML file. A file over about 180 lines is a signal to split or simplify. This is a guideline: readable code that can be discussed in discrete components matters more than the count.
