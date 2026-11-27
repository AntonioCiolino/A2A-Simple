# d20: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `A2A_DB` | `./a2a.db` | SQLite file for the A2A server's `results` table (idempotency). |
| `EMAIL_ROUTER_URL` | empty | Fixed URL of the `email_router` agent. Empty: look it up in the core's registry. |
| `CORE_URL` | `http://127.0.0.1:8000` | Core API: self-registration on start and the peer lookup (`GET /registry?tag=email`). |
| `NOTIFIER_URL` | empty | Fixed URL of the notifier. Empty: find it in the core registry by the `notify` tag. |
| `A2A_REGISTER` | `1` | `0` (or `--no-register`) skips self-registration. |

Command line: `--port` (default 9300), `--host` (default `127.0.0.1`).

## Deployment

- One process per instance: `uv run python -m src.agents.external d20 --port N`. External only (an add-on). `email_router` is a core agent the core starts at boot, so emailing works once the core is up.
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
| `email not sent (unreachable): no live agent with the 'email' tag` | Core not running at `CORE_URL`, or no live `email_router` | Start the core (it boots `email_router`). The roll itself is fine. |
| `email not sent (unreachable)` with a URL error | `EMAIL_ROUTER_URL` set to a wrong URL | Unset it to use the registry lookup. |
| `email not sent (input_required)` | No team after `to` (e.g. "email it to me") | Name a team: sales, support, billing, legal, hr. |
| A request mentioning email takes up to 10 s | `email_router` accepts connections but hangs | Restart `email_router`. |

## Scaling

Stateless: any number of instances. All of them find the same `email_router` through the core.

## Service level

Mock agent: no SLO. Typical latency is a few milliseconds plus the A2A round trip. Email requests add one A2A round trip to `email_router`.
