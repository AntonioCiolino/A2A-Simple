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

Notification, agent to agent: `notify_team()` finds the notifier by its capability tag (`src/agents/peers.py`: `NOTIFIER_URL`, else `GET $CORE_URL/registry?tag=notify`) and sends it `{"title": "Email to <team> from <sender>", "body": <body or request text>}` as a new A2A task, naming itself as the caller. The reply ends in `(notified)`, or `(notification not sent: <status>: <reason>)`; a failed notification never fails the routing. No email is actually sent.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| team found | returns `email routed to <team> (<mailbox>)` plus `[from: ..; to: ..]` when an envelope was given, plus the notification note | `completed` |
| no team, first time | `NeedsInput` | `input_required` |
| no team after the question | server declines | `rejected` |

## State

None. `MAILBOXES` is a constant with mock addresses. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Lifecycle

A core agent: living in `src/agents/core/` makes `Factory.start_core()` start one at boot when none is live. Its port comes from `AGENT_BASE_PORT` like any managed agent, so callers find it through the core's registry by its capability tag (`TAGS = ["email"]`, `GET /registry?tag=email`), not a fixed port.

## Dependencies

The `notifier` agent over A2A, for notifications only (found through the core registry; 10 s timeout).

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `email_router`) -> bus -> delivery -> this agent.
