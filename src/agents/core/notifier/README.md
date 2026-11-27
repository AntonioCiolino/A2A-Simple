# notifier

Shows a desktop notification (macOS Notification Center) with a title and a message. Other agents call it over A2A: `email_router` asks it to announce every routed email, so a single request makes a visible chain of agent-to-agent calls (core -> d20 -> email_router -> notifier).

Kind: **core** (`src/agents/core/notifier/`). The factory starts one at boot. Its Agent Card carries the capability tag `notify`, which is how other agents find it (`GET /registry?tag=notify`).

## What it is, and why it is here

`notifier` puts a notification on the Mac's screen. That is all it does, and it is deliberately the only part of the system allowed to do it.

It is a separate agent so that a side effect you can *see* happens through a call you can *trace*. When `email_router` wants to announce an email, it does not pop the notification itself: it finds the notifier by its "notify" capability in the core's registry and sends it an A2A message. The graph draws that call as a dot going straight from `email_router` to `notifier`, and the event log records who called whom and how it ended. When the notification appears on screen, you know exactly which agent-to-agent message caused it.

It is a **core** agent: it starts with the system, because other agents depend on it.

## Examples

| Request | Reply |
|---|---|
| `{"title": "Email to sales", "body": "2d6+3: [4, 5] +3 = 12"}` | `notification shown: Email to sales: 2d6+3: [4, 5] +3 = 12` |
| `notify me that the build finished` | `notification shown: A2A demo: the build finished` |
| `{"title": "nothing to say"}` | rejected: no message |
| any request with `NOTIFY_DESKTOP=0` | `notification skipped (desktop notifications off): ...` |

## Run

In the full system you do not start it: `uv run python -m src.main` boots one inside the core (`A2A_AUTOSTART=0` skips). Standalone for testing:

```
uv run python -m src.agents.external notifier --port 9312
curl -s localhost:9312/.well-known/agent-card.json
```

## Test

```
uv run pytest src/agents/core/notifier
```

Unit tests of parsing and of how `osascript` is called (arguments, never script text), then the A2A contract over a real process. The chain d20 -> email_router -> notifier is tested in `src/agents/external/d20/tests/`.

## Extend

Edit `run()` or `show()` in `agent.py` (for example another platform's notification command). Keep `NAME`, `DESCRIPTION`, `EXAMPLES`, `TAGS` and `run` exported from `__init__.py`.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), the shared conventions in [../../README.md](../../README.md), and the real A2A messages in [../../../../docs/A2A-AND-THE-BUS.md](../../../../docs/A2A-AND-THE-BUS.md).
