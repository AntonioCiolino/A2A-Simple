# funds: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `funds`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- Amount: the first number in the text (`\d+(\.\d+)?`). No number: `Rejected`.
- Account: the word after `to`, `from`, `for` or `account`; otherwise `default`.
- Direction: `remove`, `withdraw` or `subtract` anywhere in the text subtracts; anything else adds.
- A result below zero is refused (`AgentError`, not retryable) and the balance is unchanged.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| amount found, balance stays >= 0 | returns `<account> balance is <n.nn>` | `completed` |
| no amount | `Rejected` | `rejected` |
| balance would go below 0 | `AgentError(retryable=False)` | `failed`, not retryable |

## State

Table `funds(account TEXT PRIMARY KEY, balance REAL)` in `A2A_DB`. One read and one upsert per request in a single connection. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

SQLite via `src/store/db.py`.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `funds`) -> bus -> delivery -> this agent.
