# notifier: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `NOTIFY_DESKTOP` | `1` on macOS, `0` elsewhere and under pytest | `0` completes every request without showing anything. The test kit sets `0` for launched processes. |
| `A2A_DB` | `./a2a.db` | Idempotency (`results`) and the `a2a` trace events. |

## Deployment

- Started by the factory at boot, inside the core process (`A2A_AUTOSTART=1`, the default), and restored on every reboot. Standalone: `uv run python -m src.agents.external notifier --port N`.
- Notifications appear on the desktop of the user running the process: run the core in a logged-in macOS session.

## Health check

`GET /.well-known/agent-card.json` returns 200 while it serves; `GET /registry?tag=notify` on the core lists it when it is up.

## Observability

- Every call: `sqlite3 a2a.db "select body from events where kind='a2a' and body like '%notifier%' order by id desc limit 4"` (caller, phase, state, text).
- The UI graph animates each call from the caller to the notifier.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| Reply says shown, nothing on screen | Notifications off for Script Editor, or Focus / Do Not Disturb | System Settings > Notifications > Script Editor: Allow Notifications; turn Focus off. |
| `failed: could not show the notification` | Not macOS, `osascript` missing, or it took over 5 s | Run on macOS, or set `NOTIFY_DESKTOP=0`. |
| `email_router` says `notification not sent: unreachable` | Notifier deleted or not started | Start it from Agents > Start a core agent, or restart the core. |

## Scaling

Stateless. More instances only add more desktops if they run on other machines.
