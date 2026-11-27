# funds: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `funds`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- Amount: the first number in the text (`\d+(\.\d+)?`).
- No amount, and the text says `check`, `balance` or `how much is/do/does`: a **balance check** (read only). Account: the word before `'s balance`/`'s account`, or after `of`, `for` or `account`; otherwise `default`.
- No amount and not a balance check: `Rejected`.
- Account: the word after `to`, `from`, `for` or `account`; otherwise `default`.
- Direction: `remove`, `withdraw` or `subtract` anywhere in the text subtracts; anything else adds.
- A result below zero is refused (`AgentError`, not retryable) and the balance is unchanged.
- After a change is committed, `notify()` calls the notifier over A2A (`peers.call("funds", "notify", ...)`, `NOTIFIER_URL` wins when set) with title `Funds changed` and a body such as `50.00 added to alice; balance is 50.00`. A failed notification is written to stderr and never fails or undoes the change. Refused, rejected and read-only requests send nothing.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| amount found, balance stays >= 0 | returns `<account> balance is <n.nn>` | `completed` |
| balance check, account exists | returns `<account> balance is <n.nn>` | `completed` |
| balance check, no such account | returns `no account named '<account>'` (nothing is created) | `completed` |
| no amount, not a balance check | `Rejected` | `rejected` |
| balance would go below 0 | `AgentError(retryable=False)` | `failed`, not retryable |

## State

Table `funds(account TEXT PRIMARY KEY, balance REAL)` in `A2A_DB`. One read and one upsert per request in a single connection. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

SQLite via `src/store/db.py`. The `notifier` agent (`src/agents/core/notifier/`), optional: found through the core registry (`GET $CORE_URL/registry?tag=notify`) or `NOTIFIER_URL`.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `funds`) -> bus -> delivery -> this agent. After a change: this agent --A2A--> notifier (a second, visible agent to agent call; caller `funds`).
