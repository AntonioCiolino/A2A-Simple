# store

SQLite persistence for the core, using the standard library `sqlite3` with no ORM. One file (`A2A_DB`, default `./a2a.db`) holds the core tables and the agents' own tables.

| File | Role |
|---|---|
| `schema.sql` | Every table, created with `CREATE TABLE IF NOT EXISTS` on each connect. |
| `db.py` | `connect()` (WAL mode, schema, small column migrations) and one plain function per query. |

## Tables

| Table | Owner | Holds |
|---|---|---|
| `bus_messages` | bus (SQLite backend) | Every message and its state, attempts, `not_before`, last error. |
| `events` | everyone | Append-only log: publishes, orchestrator steps, plan decisions, park, dead, replay. Streamed to the UI. |
| `agents` | factory, UI | Agent rows: spec, port, status, `kind` (`managed` / `external`), `url`. |
| `results` | A2A server, delivery | Stored outcome per message id (idempotency) and conversation records for multi-turn. |
| `funds`, `queue_items` | the `funds` and `queue_handler` agents | Agent-owned data; not core. |

## Use

```python
from src.store import db
conn = db.connect()                  # or db.connect(path)
db.add_event(conn, "note", ref_id, {"any": "json"})
db.put_result(conn, message_id, body)   # first write wins; False if one existed
```

## Test

```
uv run pytest tests/test_store.py
```

The bus, reboot and agent tests exercise it as well.

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md).
