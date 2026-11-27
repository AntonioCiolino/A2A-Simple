# route_call: architecture

## Interface

- A2A JSON-RPC server built by `src/a2a_layer/server.py` from this package. Agent Card at `/.well-known/agent-card.json` with one skill, id `route_call`, its `DESCRIPTION` and `EXAMPLES`, and the retry extension.
- Input and output: plain text (`text/plain`). A completed result is the task's `result` artifact.
- Entry point: `async def run(input: str) -> str` in `agent.py`.

## Input and decision logic

- The first destination of `DESTINATIONS` (sales, support, billing) that appears as a substring of the lower-cased text wins.
- None found: `NeedsInput` asks which destination. The answer arrives on the same A2A task; the server joins the earlier turns and the answer and runs the skill again. A second answer with no destination is declined (`rejected`).

## Outcomes and A2A task states

| Case | `run()` | A2A state |
|---|---|---|
| destination found | returns `call routed to <dest> (<number>)` | `completed` |
| no destination, first time | `NeedsInput` | `input_required` |
| no destination after the question | `NeedsInput` again; the server turns it into a decline | `rejected` |

## State

None. `DESTINATIONS` is a constant. Task history for the follow-up is held by the A2A server's in-memory task store, so a restart between question and answer loses the task. The shared A2A server also stores every result by message id in the `results` table, so a duplicate delivery returns the stored result without running the skill again.

## Dependencies

None beyond the shared A2A server.

## Request flow

```
caller --A2A message--> A2A server (server.py) --text--> run() --text or exception--> task state + artifact --> caller
```

In the full system the caller is the core's delivery step: UI -> bus -> router (picks `route_call`) -> bus -> delivery -> this agent.
