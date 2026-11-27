# boom: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `boom`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- Text containing `flaky`: fails with a retryable error `FLAKY_FAILURES` (2) times for the same text, then succeeds and resets the counter.
- Otherwise text containing `retry`: always a retryable failure.
- Anything else: always a fatal (non-retryable) failure.

Words are matched case-insensitively as substrings.

## Outcomes and A2A task states

| Input | `run()` | A2A state |
|---|---|---|
| `flaky ...`, attempts 1-2 | `AgentError(retryable=True)` | `failed`, retryable |
| `flaky ...`, attempt 3 | returns text | `completed` |
| `... retry ...` | `AgentError(retryable=True)` | `failed`, retryable |
| anything else | `AgentError(retryable=False)` | `failed`, not retryable |

It never returns `rejected` or `input_required`.

## State

`_flaky_seen`, an in-memory dict from request text to failure count. It is lost on restart and is not shared between instances. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

None beyond the shared A2A server.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `boom`) -> bus -> delivery -> this agent.
