# email_router: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `A2A_DB` | `./a2a.db` | SQLite file for the A2A server's `results` table (idempotency). |
| `EMAIL_NOTIFY` | `1` on macOS, `0` elsewhere and under pytest | `1` shows a desktop notification per routed email. The test kit sets `0` for launched processes. |

Command line: `--port` (default 9300), `--host` (default `127.0.0.1`).

## Deployment

- Started by the factory at boot, inside the core process (`A2A_AUTOSTART=1`, the default); it is restored on every reboot like other managed agents. Standalone for testing: `uv run python -m src.agents.external email_router --port N`. Run the core on the Mac whose desktop should show the notifications, in a logged-in user session.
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
| `(notification failed)` | Not macOS, or `osascript` missing or timed out (5 s) | Set `EMAIL_NOTIFY=0` or run on macOS. |
| `(notification sent)` but nothing appears | Notifications off for Script Editor, or Focus mode | System Settings > Notifications > Script Editor: allow. |
| Wrong team | Keyword order: an explicit team or `to` address wins over keywords | Name the team or set `to`. |

## Scaling

Stateless: any number of instances, but notifications appear only on the machine each instance runs on.

## Service level

Mock agent: no SLO. Typical latency is a few milliseconds plus the A2A round trip. Notifications add up to 5 seconds when `osascript` is slow.
