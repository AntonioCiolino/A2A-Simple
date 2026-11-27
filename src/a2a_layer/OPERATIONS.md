# a2a_layer: operations

## Configuration

| Setting | Where | Default | Meaning |
|---|---|---|---|
| `db_path` / `A2A_DB` | `build_app` argument | `./a2a.db` | SQLite file with the `results` table (idempotency). |
| `timeout` | `send_task` argument | 10 s | Per-call limit. Delivery passes its own timeout; past it the call is `unreachable`. |

The layer reads no environment variables itself.

## Runtime

- Each agent server is a Starlette app on its own port, run by uvicorn (in the core for managed agents, in its own process for external ones).
- Task state lives in the SDK's in-memory task store: a restart forgets open `input_required` tasks, while completed results stay in `results`.
- A new HTTP client and card fetch happen per `send_task` call. That is simple and slower than a pooled client, which is fine at demo volume.

## Health

`GET /.well-known/agent-card.json` returns 200 while the server is up. The factory, the park logic and registration all use this probe.

## Observability

The layer does not log. Outcomes show up through their callers: delivery publishes `result.<task_id>` and events, and the `results` table holds every stored outcome by message id (`sqlite3 a2a.db "select * from results order by rowid desc limit 5"`).

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| `unreachable: AgentCardResolutionError` | Agent down or wrong URL | Start the agent; for external agents the core parks the message meanwhile. |
| Same answer for a repeated request | Same `message_id`: the stored result is replayed by design | Use a new message id for a new request. |
| Follow-up answer fails with an unknown task | Agent restarted between question and answer | Send the request again. |
| `results` table grows without bound | One row per message id, never deleted | Prune old rows during maintenance. |

## Upgrading the SDK

All SDK imports are in these three files. After an upgrade run `uv run pytest tests/test_a2a_layer.py tests/test_protocol.py src/agents`.
