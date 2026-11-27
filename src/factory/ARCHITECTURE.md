# factory: architecture

## Responsibilities

1. **Create.** `create_agent(goal, skills=None)`: when `skills` is not given, `plan_type` asks the planner with the same catalog the router uses, limited to internal types. It writes the agent row (`status=down`), then spawns it.
2. **Spawn.** Binds the stored port if free, otherwise the next free port from `AGENT_BASE_PORT` (500 tried). Builds the app with `a2a_layer.server.build_app`, runs `uvicorn.Server.serve(sockets=[sock])` as an asyncio task, waits until it has started, marks the row `up` with its port, and publishes `agent.up`.
3. **Core agents at boot.** `start_core()` starts one agent of every core type (`src/agents/core/`: `email_router`, `notifier`) that has no live agent. Off with `A2A_AUTOSTART=0` (the test suite does this).
4. **Restore at boot.** `restore_all` respawns every managed row, so agents come back on their old ports after a restart. `src/main.py` does this before subscribers register and before `bus.start()`.
5. **Health loop** (every 5 s):
   - Managed agents marked `up` whose card does not answer are respawned (`agent.down` with `health check failed`, then `agent.up`).
   - External agents are only probed: card answers -> `up` and `agent.up`; no answer -> `down` and `agent.down` (`external agent unreachable`). Their parked work is retried by delivery, not here.
   - Errors in the loop are recorded as `factory.health_error` events and the loop continues.
6. **Delete.** `factory.delete` (from `DELETE /agents/{id}`): mark the row down first (so the health loop does not respawn it), stop the server, remove the row, record `agent_deleted` and publish `agent.down`. Work still queued for it dead-letters as `unknown agent`. A core type with `AUTOSTART` returns at the next boot.
7. **`factory.create` consumer.** Records every outcome as an event: `create_done`, `create_reused` (UI goal and a live agent of that type exists) or `create_failed` (no internal type fits). An exception nacks the message as retryable.

## Managed vs external

| | managed | external |
|---|---|---|
| Started by | factory | operator (CLI) or UI Launch |
| Runs in | core process | own process |
| Down | respawned | marked down; its work parks |
| Row | `kind=managed`, `port` | `kind=external`, `url` |

## Dependencies

bus, store (`agents`, `events`), a2a_layer server, planner (`catalog`, `make_planner`), `src/agents` registry, uvicorn, httpx.

## Diagrams

`01-system-context`, `03-request-sequence`, `09-external-agent-lifecycle` in [../../docs/diagrams/](../../docs/diagrams/README.md).
