# ui: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `UI_PORT` | `8000` | HTTP port (binds `127.0.0.1`). |
| `A2A_DB` | `./a2a.db` | Database; `runtime/` (pidfiles, logs) sits next to it. |

## Runtime

Served by uvicorn inside the core process. External agents launched from the UI run in their own process groups and survive a core restart.

## Health

`GET /agents` returns 200 when the app, the bus and the database work.

## Observability

- Launched agents' output: `runtime/<type>-<port>.log`.
- Live events: `curl -N localhost:8000/events`; one-shot: `curl 'localhost:8000/events?once=true&since=0'`.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| Page loads but panels are empty or dead | Syntax error in the inline script | `uv run pytest tests/test_topology.py`. |
| Launch returns 409 | Port in use | Pick another port, or stop the process on it. |
| Launch returns 502 | Agent did not start within ~10 s | Read `runtime/<type>-<port>.log`. |
| Stop returns 409 | Agent was started from the CLI | Stop it where it was started. |
| Replies appear twice | Two core processes on one database | `pgrep -fl src.main`; keep one. |
| Graph shows an agent down that is running | External card probe failing | `curl <url>/.well-known/agent-card.json`. |
