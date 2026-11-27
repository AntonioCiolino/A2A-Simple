# bus: architecture

## Guarantees

- **Durable before return.** `publish` stores the message (SQLite row or Redis `XADD`) before it returns.
- **At-least-once.** A message is finished only by `ack`. A consumer that dies leaves it in flight; after `VISIBILITY_TIMEOUT` it is delivered again, which counts as an attempt.
- **Effects once.** Duplicates are possible, so consumers are idempotent on `message_id` (the A2A server stores results by it).
- **Every publish is also an event.** Both backends write an `events` row (`kind=publish`) through `src/store/db.py`; the UI streams that table.

## Message lifecycle

`pending -> in_flight -> done | dead`, plus:
- `nack(retryable=True)`: back to `pending` with `attempts + 1` and `not_before = now + BACKOFF_BASE * 2**attempts`. At `MAX_RETRIES` attempts, or when not retryable, the message goes `dead`.
- `park(not_before)`: back to `pending` until `not_before` **without** counting an attempt. Delivery parks work for a down external agent; the router parks requests while the planner is unreachable.
- `replay_dead`: `dead -> pending` with attempts reset to 0. `delete_dead` removes a dead letter for good. Both write an event (`replay`, `dead_deleted`).
- Boot: `start()` resets every `in_flight` message to `pending` before delivery resumes.

## Groups

Subscribers with the same group compete: one member gets each message, round-robin. In `SqliteBus` a message goes to one group only, the first subscribed group whose pattern matches. The core subscribes one group per topic (`router`, `delivery`, `factory`, `ui`), so this never splits a topic.

## SqliteBus

- Table `bus_messages(id, topic, key, payload, state, attempts, not_before, last_error, created_at, updated_at)`.
- One loop: reap stale in-flight rows (visibility timeout), dispatch due pending rows, then wait for an `asyncio.Event` (set on publish, nack, park) or the poll interval (1 s) as a safety net.
- A row whose payload is not valid JSON is dead-lettered (`malformed payload`) instead of crashing the loop.

## RedisBus

- One stream per topic and one consumer group per subscriber group. Read with `XREADGROUP`; handled entries are `XACK`ed and `XDEL`ed.
- Redis has no attempt counter, backoff or dead letter, so this file writes them: attempts are an entry field; a retry is a fresh `XADD` with the same message id after a delay held in the sorted set `bus:delayed`; dead entries move to the stream `dead.<topic>`.
- Stale in-flight entries are reclaimed with `XAUTOCLAIM` after the visibility timeout.
- Redis must run with `appendonly yes` and `appendfsync always` (see `docker-compose.yml`) so an acknowledged publish survives a crash.

## Why the bus owns retries

The orchestrator holds no state between runs (no LangGraph checkpointer). A graph run decides `ack`, `nack` or `park`, and the bus applies it. There is one place to look for any message's state.

## Dependencies

`src/store/db.py` (both backends: events; SQLite: messages), `src/config.py`, `redis` (Redis backend only).
