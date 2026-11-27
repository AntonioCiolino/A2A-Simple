# email_router: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `email_router`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

Envelope (optional, every field optional):
- A JSON object anywhere in the text: `{"from": ..., "to": ..., "body": ...}`. Other keys are ignored. Text that is not a JSON object stays part of the request.
- Or lines `from: ...` / `to: ...`. JSON wins when both give the same field.

Team choice, first match wins:
1. A team name as a word in the request text.
2. The `to` address starting with a team name (`support-eu@acme.com` is support).
3. Keywords: billing (invoice, refund, charge, payment, receipt), support (broken, error, bug, help, outage, password, complaint), sales (quote, pricing, demo, purchase, buy), legal (contract, lawsuit, nda, gdpr, subpoena), hr (payroll, vacation, hiring, resume, benefits).
4. Nothing: `NeedsInput` asks which team.

Notification: when enabled, `osascript` runs `display notification` with the title `Email to <team> from <sender>` and the body (or the request text). The texts are passed as `argv`, never spliced into the AppleScript. The reply ends in `(notification sent)` or `(notification failed)`; a failed notification never fails the routing. No email is actually sent.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| team found | returns `email routed to <team> (<mailbox>)` plus `[from: ..; to: ..]` when an envelope was given | `completed` |
| no team, first time | `NeedsInput` | `input_required` |
| no team after the question | server declines | `rejected` |

## State

None. `MAILBOXES` is a constant with mock addresses. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Lifecycle

A core agent: `AUTOSTART = True` in `agent.py` makes `Factory.start_core()` start one at boot when none is live. Its port comes from `AGENT_BASE_PORT` like any managed agent, so callers find it through the core's registry by its capability tag (`TAGS = ["email"]`, `GET /registry?tag=email`), not a fixed port.

## Dependencies

`osascript` (macOS) for notifications only.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `email_router`) -> bus -> delivery -> this agent.
