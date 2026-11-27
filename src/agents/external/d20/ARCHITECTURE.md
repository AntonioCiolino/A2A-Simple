# d20: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `d20`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- If the text contains `email`, `e-mail` or `mail`, only the part before that word is parsed as dice; the word after the next `to` is the team.
- Dice: the first `NdM` with an optional `+K`/`-K`. `N` defaults to 1; no dice at all means `1d20`. Limits: 1-100 dice, 2-1000 sides.
- `advantage` / `disadvantage` with one die: roll twice, keep the higher / lower.
- Randomness: `random.SystemRandom`.

Agent to agent: after rolling, `email_roll()` sends `email to <team> {"from": "d20", "body": "<roll>"}` to the `email_router` agent with the shared A2A client (`src/a2a_layer/client.py`), as a new task with a fresh message id. The roll is always returned. If the email agent completes, its reply is appended as `email: ...`; otherwise `email not sent (<status>): <reason>` is appended. The d20 task still completes, so a missing email agent never loses a roll.

Finding the peer (`find_peer`): `EMAIL_ROUTER_URL` when set; otherwise ask the core's registry by capability, `GET $CORE_URL/registry?tag=email`, which returns Agent Cards, and use the first card's interface URL. No peer found: the roll is returned with `email not sent (unreachable): no live agent with the 'email' tag in the core registry`. The real messages are in [../../../../docs/A2A-AND-THE-BUS.md](../../../../docs/A2A-AND-THE-BUS.md).

Plain rolls (no email word): `notify_roll()` sends `{"title": "d20 roll", "body": <roll>}` to the agent tagged `notify` (`NOTIFIER_URL` wins), through `src/agents/peers.py`, and appends `notified` or `notification not sent (<status>): <reason>`. Emailed rolls are not notified here: `email_router` does it, so each roll pops up once.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| valid dice | returns the roll (plus an email line when asked) | `completed` |
| dice out of range | `AgentError(retryable=False)` | `failed`, not retryable |
| email agent down, or asks a question | returns the roll plus `email not sent (...)` | `completed` |

## State

None. Each email call uses a new random message id, so a redelivered d20 message (served from the stored result) does not send a second email. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

`email_router` agent over A2A, only for requests that mention email. Timeout: 10 seconds per call.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `d20`) -> bus -> delivery -> this agent.
