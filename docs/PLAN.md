# Plan

Checklist so nothing is lost. Each phase ends with a runnable demo step and a passing test. See `ARCHITECTURE.md` for the design.

## Decisions to confirm before coding
- [ ] Python 3.12 via `uv` (system Python is 3.10). Assumed yes.
- [x] Bus: SQLite default, Redis Streams with persistence as the swap-in (decided).
- [ ] `a2a-sdk` 1.x (latest is 1.3.1; 0.3.x is the older API). Phase 0 verifies the API and pins one.
- [ ] Mock agent types (`src/agents/`) are keyword-matched, with no LLM key needed. An LLM planner is added later at one seam.
- [ ] UI is a plain HTML page served by FastAPI (no Node build).

## Phase 0: spike (de-risk the SDK)
- [ ] `uv init`, pin deps: `a2a-sdk`, `fastapi`, `uvicorn`, `httpx`, `pytest`, `pytest-asyncio`.
- [ ] One echo agent as an A2A server, one client call, card fetched. Record exact SDK imports in `a2a_layer/`.
- Done when: client gets an echo reply over real HTTP.

## Phase 1: store (req 5 foundation)
- [ ] `store/schema.sql`, `store/db.py` (connect, migrate, message state transitions, events).
- Done when: tests cover state transitions and survive reopening the DB file.

## Phase 1b: message bus (req 3b)
- [ ] `bus/bus.py`: `publish`, `subscribe` (with group), `ack`, `nack`, visibility timeout, backoff, dead-letter, `replay_dead`.
- [ ] `bus/topics.py`: topic names as constants.
- [ ] `bus/sqlite_bus.py` is the first implementation and the reference behavior.
- Done when: tests show publish-before-return durability, redelivery of unacked messages, dead-letter after max attempts, and recovery after reopening the DB.

## Phase 1c: Redis bus backend (swap-in)
- [ ] `docker-compose.yml`: Redis with `--appendonly yes --appendfsync always` and a named volume.
- [ ] `bus/redis_bus.py`: Streams and consumer groups, attempt counter, dead-letter stream, `replay_dead`.
- [ ] `BUS_BACKEND` switch in `config.py`.
- Done when: the same bus test suite passes on both backends, including `docker restart redis` mid-flight with no lost message.
- Build this after Phase 4, so the first end-to-end demo runs on SQLite. Listed here so it is not forgotten.

## Phase 2: A2A layer and agent types (req 2, mocks)
- [ ] `a2a_layer/server.py`: build an A2A server from `AgentSpec` plus the agent-type list.
- [ ] `a2a_layer/client.py`: `send(agent_url, message_id, text) -> result`.
- [ ] Agent types (one package each): `grocery_price`, `route_call`, `funds` (add/remove), `boom` (throws, retryable and fatal variants), `queue_handler`.
- Done when: each agent type answers through an A2A server in a test.

## Phase 3: factory (req 4)
- [ ] `AgentSpec`, `plan_skills(goal_prompt)`, `create_agent`, `stop_agent`, `restore_all`, health check and respawn. Subscribes `factory.create`, publishes `agent.up` / `agent.down`.
- Done when: "create an agent that looks up grocery prices" yields a live agent with a card listing that agent type.

## Phase 4: orchestrator (req 3, 5)
- [ ] `router.py`: subscribe `request.new`, match to an agent by agent type, else publish `factory.create`, then publish `work.<agent>`.
- [ ] `delivery.py`: subscribe `work.*`, send over A2A, publish `result.<task_id>`, `ack` or `nack`. Idempotent on message id. Retry, dead-letter and replay come from the bus.
- Done when: sad-path tests pass (error, agent down, no route, duplicate, kill and restart).

## Phase 5: UI (req 1)
- [ ] FastAPI (publishes to and subscribes from the bus): `POST /messages`, `GET /agents`, `POST /agents`, `GET /events` (SSE), `GET /dead`, `POST /dead/{id}/replay`.
- [ ] `static/index.html`: message box, agent list, live event log, dead letters.
- Done when: the full demo script below works from the browser.

## Phase 6: reboot test and docs
- [ ] Scripted test, run on both bus backends: submit messages, kill the process mid-flight, restart, verify all messages end `done` or `dead`, none missing.
- [ ] `README.md`: run steps, directory tour, the demo script.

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
