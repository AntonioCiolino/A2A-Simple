# queue_handler: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `A2A_DB` | `./a2a.db` | SQLite file for the A2A server's `results` table (idempotency) and the `queue_items` table. |

Command line: `--port` (default 9300), `--host` (default `127.0.0.1`).

## Deployment

- One process per instance: `uv run python -m src.agents.external queue_handler --port N`. Normally started by the factory. All instances must share one `A2A_DB`.
- Binds to `127.0.0.1` by default. Binding to another interface exposes an unauthenticated endpoint (see SECURITY.md).
- Startup takes about a second. There is no warm-up or external dependency at startup.

## Health check

`GET /.well-known/agent-card.json` returns 200 with the card when the process is serving. The factory and the core's park logic use the same probe.

## Observability

- uvicorn logs at `warning` level to stderr; the skill itself does not log.
- Every routed request appears in the core's event log (`GET /events`) and, on failure, in the dead letters with a trace (`GET /dead/{id}/trace`).
- Stored results: `sqlite3 a2a.db "select * from results order by rowid desc limit 5"`.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| Messages parked for this agent | Process down (external) | Start it again on the same port; parked messages are delivered without consuming retries. |
| `Address already in use` at start | Another process on the port | `lsof -i :N`, stop it or pick another port and re-register. |
| Drain returns fewer items than expected | Two concurrent drains split the items | Run one instance (see Scaling). |
| Database grows | Done rows are never deleted | `DELETE FROM queue_items WHERE state='done'` during maintenance. |

## Scaling

Drain reads then updates without a lock, so two instances draining at once can return the same item twice. Run one instance, or claim rows atomically (`UPDATE ... RETURNING`) before scaling out.

## Service level

Mock agent: no SLO. Typical latency is a few milliseconds plus the A2A round trip. 
