# store: architecture

## Design

- **One file, many connections.** Each component opens its own connection (`check_same_thread=False`, `row_factory = sqlite3.Row`). WAL mode lets readers (the UI's SSE tail) run while a writer commits.
- **Schema on connect.** `connect()` runs `schema.sql` every time (idempotent) and adds the `agents.kind` and `agents.url` columns to databases created before external agents existed. There is no migration framework.
- **Plain functions.** `db.py` exposes one function per query: messages (`insert_message`, `due_messages`, `set_state`, `reset_in_flight`, `stale_in_flight`, `count_queued`, `delete_message`), agents (`put_agent`, `get_agent`, `list_agents`, `set_agent_status`, `delete_agent`), events (`add_event`, `list_events`, `events_for`) and results (`get_result`, `put_result`).
- **Commit per call.** Each write function commits, so a function's effect is durable when it returns. The one exception is the orchestrator's `commit` hook in `graph.run`, which places a write right next to the ack.

## Ownership rules

- `bus_messages` is written only by `SqliteBus`. Other code reads it through the bus API or the UI's dead-letter endpoints.
- `events` is append-only. `events_for` gathers one message's history for `GET /dead/{id}/trace`: rows whose `ref_id` matches, or whose body mentions the request's message id.
- `results` has `message_id` as its primary key and first-write-wins semantics (`put_result`), which is what makes redelivery safe.
- Agent tables (`funds`, `queue_items`) sit in the same file for convenience and are owned by those agents. The core never reads them.

## Message states in `bus_messages.state`

`pending | in_flight | done | dead`. Parking and backoff are `pending` with a future `not_before`.
