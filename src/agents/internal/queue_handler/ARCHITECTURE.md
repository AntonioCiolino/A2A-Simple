# queue_handler: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `queue_handler`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- Enqueue: text starting with `enqueue`, `queue` or `hold` (optionally `please` first, optionally a `:`). The rest of the text is the item.
- Drain: text containing `drain` or `dequeue`. Returns pending items oldest first and marks them `done`.
- Anything else: `Rejected`.

All items go to one queue named `default`.

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| enqueue | returns `enqueued: <item>` | `completed` |
| drain | returns `drained <n>: <items joined by '; '>` | `completed` |
| anything else | `Rejected` | `rejected` |

## State

Table `queue_items(id, queue, payload, state)` in `A2A_DB`. Drained rows stay with `state='done'`. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

SQLite via `src/store/db.py`.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `queue_handler`) -> bus -> delivery -> this agent.
