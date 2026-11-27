# grocery_price: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `grocery_price`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- The first item of `PRICES` (milk, bread, eggs, apple, cheese) that appears as a substring of the lower-cased text wins.
- No item found: `Rejected`, listing the items it knows.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| known item | returns `<item> costs $<n.nn>` | `completed` |
| no known item | `Rejected` | `rejected` |

## State

None. `PRICES` is a constant in `agent.py`. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

None beyond the shared A2A server.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `grocery_price`) -> bus -> delivery -> this agent.
