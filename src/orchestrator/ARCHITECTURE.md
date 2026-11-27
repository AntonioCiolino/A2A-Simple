# orchestrator: architecture

## Rules

- **The bus is the only state.** No LangGraph checkpointer and no queues held here. A graph run reads one bus message, decides, and returns an action; `graph.run` then applies it to the bus: `ack`, `nack(error, retryable)` or `park(not_before, reason)`. Retry, backoff and dead letters stay in the bus.
- **One hop.** A request goes to exactly one agent. Multi-step requests are not supported (`docs/TODO.md`).
- **Visible steps.** Every node publishes `event.orchestrator.step` `{node, phase: start|finish, message_id}`, which the UI uses to highlight the active step.

## Router (`request.new`)

1. `receive`: reads `message_id` and `text`.
2. `plan`:
   - A reply (`reply_to` set, and a stored conversation for it) skips the planner and goes back to the agent that asked, with its A2A `task_id` and `context_id`.
   - Otherwise the planner gets the text and the catalog (agent types, descriptions and examples from Agent Cards). Its decision is recorded as an `events` row (`kind=plan`) for traces.
   - Planner unavailable: **park** for `PLANNER_PARK_RETRY` seconds, no attempt used. No type fits: **nack `no_route`, not retryable** (dead letter).
3. `match`: `find_agent` returns the first agent row that serves the type and is up, or is external (a down external agent still matches, so its work parks instead of being rerouted).
4. `dispatch`: publish `work.<agent_id>` and ack.
5. `create_agent` (no agent of the type): publish `factory.create` on the first attempt only, then nack `no_route` as retryable. The request comes back with backoff and dispatches once the factory's agent is up; if no agent ever appears it dies after `MAX_RETRIES`.

## Delivery (`work.<agent_id>`)

1. `receive`: looks up a stored outcome under `delivery:<message_id>`. If one exists, `replay` republishes it and acks, so nothing runs twice.
2. `deliver`: resolves the agent URL (external: stored URL; managed: `127.0.0.1:<port>`), calls `send_task` with the message id (and A2A task/context for follow-ups).
3. Route on the A2A outcome:
   - `completed`, `rejected`, `input_required` -> `result`: publish `result.<task_id>` with status `done`, `rejected` or `input_required`. For `input_required` it also stores the conversation (agent id, task id, context id) so the user's reply continues the task. The stored outcome is written right before the ack (`commit` hook).
   - `unreachable` from an **external** agent -> `park` for `EXTERNAL_PARK_RETRY` seconds, no attempt used, until `EXTERNAL_PARK_TTL` from publish; after that it fails, not retryable.
   - anything else (`failed`, managed `unreachable`) -> `fail`: publish a result with status `failed` (will retry) or `dead` (last attempt or not retryable), then nack.

## Why two graphs

Routing and delivery fail differently: a planner outage parks requests, an agent outage parks or retries work. Separate topics and graphs keep each failure on its own message.

## Dependencies

bus (`Bus`, `topics`), store (`events`, `results`, `agents`), a2a_layer client, planner, LangGraph.

## Diagrams

Generated from code: [../../docs/orchestrator-graph.md](../../docs/orchestrator-graph.md). End to end: `03-request-sequence`, `04-multi-turn-sequence` in [../../docs/diagrams/](../../docs/diagrams/README.md).
