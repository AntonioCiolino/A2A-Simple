# Plan

Checklist so nothing is lost. Each phase ends with a runnable demo step and a passing test. See `ARCHITECTURE.md` for the design.

## Decisions to confirm before coding
- [x] Python 3.12 via `uv` (system Python is 3.10). Assumed yes.
- [x] Bus: SQLite default, Redis Streams with persistence as the swap-in (decided).
- [x] `a2a-sdk` 1.x (latest is 1.3.1; 0.3.x is the older API). Phase 0 verifies the API and pins one.
- [x] Mock agent types (`src/agents/`) are keyword-matched, with no LLM key needed. An LLM planner is added later at one seam.
- [x] UI is a plain HTML page served by FastAPI (no Node build).

## Phase 0: spike (de-risk the SDK)
- [x] `uv init`, pin deps: `a2a-sdk`, `fastapi`, `uvicorn`, `httpx`, `pytest`, `pytest-asyncio`.
- [x] One echo agent as an A2A server, one client call, card fetched. Record exact SDK imports in `a2a_layer/`.
- Done when: client gets an echo reply over real HTTP.

## Phase 1: store (req 5 foundation)
- [x] `store/schema.sql`, `store/db.py` (connect, migrate, message state transitions, events).
- Done when: tests cover state transitions and survive reopening the DB file.

## Phase 1b: message bus (req 3b)
- [x] `bus/bus.py`: `publish`, `subscribe` (with group), `ack`, `nack`, visibility timeout, backoff, dead-letter, `replay_dead`.
- [x] `bus/topics.py`: topic names as constants.
- [x] `bus/sqlite_bus.py` is the first implementation and the reference behavior.
- Done when: tests show publish-before-return durability, redelivery of unacked messages, dead-letter after max attempts, and recovery after reopening the DB.

## Phase 1c: Redis bus backend (swap-in)
- [x] `docker-compose.yml`: Redis with `--appendonly yes --appendfsync always` and a named volume.
- [x] `bus/redis_bus.py`: Streams and consumer groups, attempt counter, dead-letter stream, `replay_dead`. (Redis tested via the equivalent `a2a-reboot-redis` container; compose itself failed on a port clash)
- [x] `BUS_BACKEND` switch in `config.py`.
- Done when: the same bus test suite passes on both backends, including `docker restart redis` mid-flight with no lost message.
- Build this after Phase 4, so the first end-to-end demo runs on SQLite. Listed here so it is not forgotten.

## Phase 2: A2A layer and agent types (req 2, mocks)
- [x] `a2a_layer/server.py`: build an A2A server from `AgentSpec` plus the agent-type list.
- [x] `a2a_layer/client.py`: `send(agent_url, message_id, text) -> result`.
- [x] Agent types (one package each): `grocery_price`, `route_call`, `funds` (add/remove), `boom` (throws, retryable and fatal variants), `queue_handler`.
- Done when: each agent type answers through an A2A server in a test.

## Phase 3: factory (req 4)
- [x] `AgentSpec`, `plan_skills(goal_prompt)`, `create_agent`, `stop_agent`, `restore_all`, health check and respawn. Subscribes `factory.create`, publishes `agent.up` / `agent.down`.
- Done when: "create an agent that looks up grocery prices" yields a live agent with a card listing that agent type.

## Phase 4: orchestrator (req 3, 5)
- [x] `router.py`: subscribe `request.new`, match to an agent by agent type, else publish `factory.create`, then publish `work.<agent>`.
- [x] `delivery.py`: subscribe `work.*`, send over A2A, publish `result.<task_id>`, `ack` or `nack`. Idempotent on message id. Retry, dead-letter and replay come from the bus.
- Done when: sad-path tests pass (error, agent down, no route, duplicate, kill and restart).

## Phase 5: UI (req 1)
- [x] FastAPI (publishes to and subscribes from the bus): `POST /messages`, `GET /agents`, `POST /agents`, `GET /events` (SSE), `GET /dead`, `POST /dead/{id}/replay`.
- [x] `static/index.html`: message box, agent list, live event log, dead letters.
- Done when: the full demo script below works from the browser.

## Phase 6: reboot test and docs
- [x] Scripted test, run on both bus backends: submit messages, kill the process mid-flight, restart, verify all messages end `done` or `dead`, none missing.
- [x] `README.md`: run steps, directory tour, the demo script.

## Demo script (for the crowd)
1. Ask "price of milk". No agent exists, so the factory spawns one and the answer returns.
2. Ask it to route a call. A second agent appears.
3. Add and remove funds.
4. Trigger the error skill. Watch the retry, then the dead letter. Replay it.
5. Kill the server mid-queue, restart, and show the messages complete.
6. Set `BUS_BACKEND=redis`, restart, and repeat step 5. Same behavior, different bus. Discuss the `appendfsync` trade-off here.

## Risks
- a2a-sdk 1.x API differs from most online examples (0.3.x). Mitigation: Phase 0 spike, and only `a2a_layer/` imports the SDK.
- The SQLite bus is not a high-throughput broker. Fine for a demo; Redis is the swap-in.
- Redis durability depends on `appendfsync always`. Mitigation: set in compose, and the Redis restart test proves it.
- Keyword matching is crude. Mitigation: it is a mock; the seam for an LLM is `plan_skills`.
- Respawn on the same port after a crash. Mitigation: ports are stored in `agents` and reassigned if busy.

## Phase 7: live system graph (2D directed force graph)
- [x] `GET /topology` returns current nodes (ui, bus, orchestrator, factory, agent instances) and links.
- [x] `src/ui/static/graph.js` (D3, vendored locally, no CDN, no build): directed force layout with arrows; agents appear on `agent.up` and vanish on `agent.down`; a dot travels along an edge per message from the existing SSE events; dead letters red; respawning agent pulses.
- [x] Tests: topology endpoint (empty, after create, after stop, after kill), event-to-edge mapping.
- Done when: creating an agent and sending a message is visible as a node appearing and a dot moving, on a real browser run.

## Phase 8: drill into the orchestrator while it executes (LangGraph)
- [x] Rebuild the orchestrator flow (receive, match agent, create agent if none, deliver, result or dead) as a LangGraph inside `src/orchestrator/`. Public interface unchanged.
- [x] Single source of truth: the bus. One graph run handles one bus message. Checkpointer off or in-memory. Ack only after the graph finishes. Retry, backoff and dead-letter stay in the bus, never in LangGraph.
- [x] Publish each node start/finish as `event.orchestrator.step` on the bus. Add `draw_mermaid()` output to docs.
- [x] Graph UI: click the orchestrator node to expand its steps as a sub-graph; active step highlighted.
- Done when: all existing sad-path, negative and reboot tests pass unchanged on both bus backends, the five agent types are untouched, and the sub-graph updates live during a request.
- Later option: 3D view with `3d-force-graph` on the same `/topology` and events data.

## Phase 9: external agents (separate process, outside the run path)
- [x] Standalone runner: `uv run python -m src.agents.external <agent_type> --port 9300` serves any existing agent type as an A2A server in its own process. Same package, no code change to the type.
- [x] Registration: `POST /agents/external {url}` fetches the Agent Card and stores the agent with `kind=external` and `url` in `agents`. The factory never spawns or respawns it; it only health-checks it.
- [x] Parking rule (decision): when an external agent is unreachable, its messages stay `pending` with a `not_before` and the attempt counter does NOT increase. They are released when the health check sees the agent up. Dead-letter happens only for fatal agent errors or a message TTL (`EXTERNAL_PARK_TTL`, default 1 hour). Managed agents keep the existing retry-then-dead rule.
- [x] UI: external agents drawn with a distinct border; down = grey with "DOWN"; a badge shows queue depth per agent (messages parked for it); the edge dots visibly stop, then flow again on recovery. `GET /agents` returns `kind`, `status`, `queued`.
- [x] Tests (both bus backends): stop the external agent, send N messages, assert queued == N and none dead; restart it, assert all N done in order, none lost, no duplicate side effects (funds applied once); restart the core while the external agent is down, then bring it up; external agent dies mid-request (at-least-once, idempotent); TTL expiry goes dead; bad URL / not an A2A card rejected with 4xx; external agent returns garbage.
- [x] UI launch/stop: `POST /agents/external/launch {type, port}` starts `python -m src.agents.external` detached (own session/process group, log and pidfile under gitignored `runtime/` next to the DB), waits for the Agent Card, registers by URL. `POST /agents/external/{id}/stop` kills only that process group; agents started from the CLI get 409 "not launched by the core". Bad type, port outside 1024-65535, busy port: 4xx. UI: type select, port field, Launch, per-row Stop. Tests in `tests/test_launch.py` (both bus backends); real run in `docs/real-run-external-launch.txt`.
- Done when: demo step works: kill the external agent in a terminal, watch the queue badge climb in the UI, restart it, watch it drain.

## Phase 10: Laya planner in the orchestrator (replaces keyword matching)
- [x] `src/orchestrator/planner.py`: `Planner` interface: `plan(text, agent_types) -> list[str]`. Implementations: `LayaPlanner` (default), `OpenAICompatPlanner` (optional), `StubPlanner` (tests). Chosen by `PLANNER=laya|openai|stub`.
- [x] `LayaPlanner`: one POST to `LAYA_URL` (default `http://127.0.0.1:9931/v1/systemone`) with `state` = user text and one `noul` question per agent type built from its `DESCRIPTION`. Wire format as in `/Volumes/FastDisk/AI/laya/gate.py`. Laya model files: `/Volumes/FastDisk/AI/laya/models/` (Q8_0 default).
- [x] Remove `plan_skills` keyword matching and each type's `KEYWORDS`. Router and factory use the planner output.
- [x] Planner unreachable: the request stays queued on the bus (parking rule), never dead for that reason alone. Planner returns no types: dead with reason `no_route`.
- [x] Decision: single-hop routing only for now (one agent per request). Multi-step ordering ("A then B") is deferred.
- [x] Tests use `StubPlanner`; one integration test against a live Laya, skipped if port 9931 is down. Negative tests: Laya down, garbage JSON, timeout, empty answer.
- Done when: the demo routes by Laya, and every existing sad-path, negative and reboot test still passes.

Note: the UI items (graph, sub-graph, DOWN/badge/dots) are covered by the topology/step-mapping/`/agents` tests; no real-browser run was done, so the "Done when" browser checks are not claimed.
## Phase 11: routing quality (examples through the Agent Card, evidence first)
- [x] Labelled routing eval in `tests/routing_eval/` (56 held-out over 7 agent types, 14 plain negatives, 11 near-miss, plus a 15+5 second set) with a runner; results in `docs/routing-eval.md`, raw runner output in `docs/routing-eval-runs/`.
- [x] Variants A (noul per type), B (choice), C (examples in the question), D (C + floors), E (examples as the options), ED (E + floors) compared on live Laya. Default ED (see the review round below for numbers). Round-1 numbers for C (88%) no longer hold at 7 types and are not used.
- [x] Registration through the Agent Card: `EXAMPLES` per agent type, published in each skill's `examples`; the planner builds its question from the live cards (built-in plus registered external agents), so a new agent type is routable with no planner change.
- [x] Laya has no training or examples input (checked server code and README); examples can only travel as text. Only text in the options reaches the model at 7 types, hence variant E.
- [x] Negative tests: no examples, malformed examples, zero agents, unknown label, duplicate labels, very long and empty utterance. PlannerUnavailable still parks.
- Known gap: with the default ED, "add 10 to alice" still gets no route (Laya picks `funds` at 0.46, under the funds floor 0.67); variant E routes it (see eval doc).
- [x] Review round 2: at 7 agent types variant C's examples never reach Laya (192-token question+options budget, `max_head_tokens` in the GGUF), so C fell to 46%. New variants E (examples as the options) and ED (E + floors). Default ED: 44/56 (79%) held-out, 15/15 second set, 14/14 + 5/5 negatives, 8/11 near-miss, ~56 ms. A down external agent keeps its last good card skills (or its registered skill names), so its messages park instead of `no_route`.
