# email_router: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `A2A_DB` | `./a2a.db` | SQLite file for the A2A server's `results` table (idempotency). |
| `NOTIFIER_URL` | empty | Fixed URL of the notifier agent. Empty: find it in the core registry by the `notify` tag. |
| `CORE_URL` | `http://127.0.0.1:8000` | Core API for that lookup. |

Command line: `--port` (default 9300), `--host` (default `127.0.0.1`).

## Deployment

- Started by the factory at boot, inside the core process (`A2A_AUTOSTART=1`, the default); it is restored on every reboot. Standalone for testing: `uv run python -m src.agents.external email_router --port N`.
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
| d20 says `no live email_router agent` | Core started with `A2A_AUTOSTART=0`, or the agent was stopped | Restart the core with autostart on, or create it from the UI ("route an email"). |
| `Address already in use` at start | Another process on the port | `lsof -i :N`, stop it or pick another port and re-register. |
| `(notification not sent: unreachable: ...)` | Notifier not running, or `NOTIFIER_URL` wrong | Restart the core (it boots the notifier) or start it under Core agents. |
| `(notification not sent: failed: ...)` | The notifier could not show it (not macOS, osascript missing) | See the notifier's OPERATIONS.md. |
| `(notified)` but nothing appears | macOS hides it | See the notifier's OPERATIONS.md (Script Editor permission, Focus). |
| Wrong team | Keyword order: an explicit team or `to` address wins over keywords | Name the team or set `to`. |

## Scaling

Stateless: any number of instances. All of them call the same notifier.

## Service level

Mock agent: no SLO. Typical latency is a few milliseconds plus the A2A round trip. The notifier call adds one A2A round trip.
