# notifier: architecture

## Interface

- A2A JSON-RPC server (`src/a2a_layer/server.py`). Agent Card at `/.well-known/agent-card.json`: one skill, id `notifier`, tags `notifier` and `notify`.
- Input: a JSON object `{"title": ..., "body": ...}` (both optional) or plain text. Output: plain text, the task's `result` artifact.

## Input and decision logic

1. `parse()`: a JSON object gives `title` (default `A2A demo`) and `body`. Plain text becomes the body after a leading phrase such as `notify me that`, `alert me with`, `pop up`, `send me a desktop notification saying` is removed. Title capped at 100 characters, body at 500.
2. Empty body: `Rejected`.
3. Notifications off (`NOTIFY_DESKTOP=0`, or not macOS, or under pytest): completes with `notification skipped (desktop notifications off): <title>: <body>`.
4. Otherwise `show()` runs `osascript -e 'on run argv' -e 'display notification (item 1 of argv) with title (item 2 of argv)' -e 'end run' <body> <title>` with a 5 s limit. Success completes with `notification shown: <title>: <body>`; failure is a fatal `AgentError`.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| shown | `notification shown: ...` | `completed` |
| notifications off | `notification skipped ...` | `completed` |
| no message | `Rejected` | `rejected` |
| osascript missing, failed or timed out | `AgentError(retryable=False)` | `failed`, not retryable |

## Who calls it

`email_router` (`notify_team()`), through `src/agents/peers.py`: find the peer by tag in the core registry, then `send_task(..., caller="email_router")`. The server records an `a2a` event for the start and the finish of every task it runs, with the caller, so the UI graph draws the call from `email_router` to `notifier`.

## State and lifecycle

No state. A core agent: `Factory.start_core()` starts one at boot when none is live; its port comes from `AGENT_BASE_PORT`, so callers use the registry, never a fixed port.

## Dependencies

`osascript` (macOS) only.
