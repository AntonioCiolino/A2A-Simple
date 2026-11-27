# orchestrator: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `PLANNER` and the planner settings | see [planner/OPERATIONS.md](planner/OPERATIONS.md) | How requests are routed. |
| `PLANNER_PARK_RETRY` | `5` | Seconds a request waits parked while the planner is unreachable. |
| `EXTERNAL_PARK_RETRY` | `5` | Seconds between delivery attempts to a down external agent. |
| `EXTERNAL_PARK_TTL` | `3600` | Seconds from publish after which parked work fails instead of waiting. |
| `MAX_RETRIES`, `BACKOFF_BASE` | `3`, `1.0` | Bus retry policy, used for failed work and for waiting on the factory. |

Delivery's A2A timeout is 10 seconds per call (constructor argument).

## Runtime

Runs inside the core process (`uv run python -m src.main`). It has no ports of its own.

## Observability

- Step events: `sqlite3 a2a.db "select body from events where body like '%orchestrator.step%' order by id desc limit 10"`.
- Routing decisions: `sqlite3 a2a.db "select body from events where kind='plan' order by id desc limit 3"`, which shows Laya's per-option probabilities and who decided.
- Parks: `kind='park'` and `kind='planner_unavailable'` events.
- One request's full story: `GET /dead/{id}/trace` for dead letters; the UI graph animates live steps.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| Dead letter `no_route` right away | The planner chose no type | Check the `plan` event; add or tune the agent's `EXAMPLES`, or start the right external agent. |
| Dead letter `no_route` after retries | The factory never brought up an agent of the planned type | Check the factory's `create_failed` events. |
| Requests wait and nothing happens | Planner unreachable (parked) | Start Laya / check the OpenAI key; parked requests resume by themselves. |
| Work for an external agent waits | Agent down (parked) | Start it on its registered URL; work resumes without losing attempts. |
| Reply to a question goes to a new agent | Conversation not found (agent deleted) | Send the full request again. |
| Unexpected agent chosen | Routing ambiguity | Read the `plan` event; run the routing eval (`docs/routing-eval.md`). |
