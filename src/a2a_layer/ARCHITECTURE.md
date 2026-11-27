# a2a_layer: architecture

## Responsibility

Speak A2A (JSON-RPC binding, protocol version 1.0) on both sides: serve agents and call them. No routing, retry or persistence policy lives here, apart from the server's idempotency store.

## Agent Card (`card.py`)

- `name` and `description` from the `AgentSpec`; `version` `1.0.0`; one `JSONRPC` interface at the agent's URL.
- One skill per agent type: `id` = `name` = `tags[0]` = the type's `NAME`, then its optional `TAGS` (capabilities, e.g. `email`), plus its `DESCRIPTION` and `EXAMPLES`. The planner reads these fields to route.
- `capabilities.streaming = false`. Input and output modes: `text/plain`.
- Extension `https://github.com/AntonioCiolino/A2A-Simple/ext/retry/v1` (`required: false`). A2A has no field for "may this failed task be retried", so a failed task's status message carries `metadata[<uri>] = {"retryable": bool}`.

## Server (`server.py`)

1. The SDK's `DefaultRequestHandlerV2` with an `InMemoryTaskStore` receives `SendMessage`.
2. `SkillExecutor.execute` creates the task on first contact, then checks the `results` table for the message id. A stored result is replayed and nothing runs again.
3. Otherwise it picks the skill (an agent with one skill always runs it) and calls `run(text)`. On a follow-up to an `input_required` task, the text is the user's earlier turns plus the answer, one per line.
4. The outcome is stored by message id, then emitted:

| `run()` | Task |
|---|---|
| returns text | artifact `result`, then `COMPLETED` |
| `Rejected` | `REJECTED`, reason in the status message |
| `NeedsInput` | `INPUT_REQUIRED` with the question; a second `NeedsInput` on the same task becomes `REJECTED` |
| `AgentError` | `FAILED`, text `retryable:...` or `fatal:...`, plus the retry extension metadata |
| other exception | `FAILED`, not retryable |

`cancel` moves the task to `CANCELED`.

## Client (`client.py`)

- Creates an SDK client from the agent's card (`create_client`, non-streaming) and sends one text message with the caller's `message_id`, plus `task_id` and `context_id` to continue a task.
- Maps the final task state to `completed | failed | rejected | input_required | canceled | auth_required`. Any transport error, timeout or missing task is `unreachable` (retryable), never a skill result.
- `retryable` comes from the extension metadata, falling back to the legacy `retryable:` text prefix for agents without the extension.
- A completed result is the artifacts' text, falling back to the status message.

## Dependencies

`a2a-sdk`, `httpx`, Starlette; `src/store/db.py` for the `results` table; `src/agents` for the `Rejected`, `NeedsInput` and `AgentError` types.

## Diagrams

[../../docs/diagrams/README.md](../../docs/diagrams/README.md): task states (07), multi-turn (04), agent to agent (05).
