# bus: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `BUS_BACKEND` | `sqlite` | `sqlite` or `redis`. |
| `A2A_DB` | `./a2a.db` | SQLite file: messages (SQLite backend) and events (both). |
| `REDIS_URL` | `redis://localhost:6379` | Redis backend only. |
| `MAX_RETRIES` | `3` | Attempts before a message is dead. |
| `BACKOFF_BASE` | `1.0` | Seconds; retry delay = base x 2^attempts. |
| `VISIBILITY_TIMEOUT` | `30` | Seconds an unacked message stays in flight before redelivery. |

## Running Redis

```
docker compose up -d redis              # AOF on, appendfsync always
REDIS_PORT=6380 docker compose up -d redis && export REDIS_URL=redis://localhost:6380   # if 6379 is taken
BUS_BACKEND=redis uv run python -m src.main
```

Run exactly one core process per bus: two consumers on one SQLite file both deliver. Check with `pgrep -fl src.main`.

## Inspecting state

SQLite:
```
sqlite3 a2a.db "select state, count(*) from bus_messages group by state"
sqlite3 a2a.db "select id, topic, attempts, last_error from bus_messages where state='dead'"
sqlite3 a2a.db "select topic, count(*) from bus_messages where state in ('pending','in_flight') group by topic"
```
Redis: `redis-cli --scan --pattern 'dead.*'`, `redis-cli XLEN request.new`, `redis-cli ZCARD bus:delayed`.

UI and API: Dead letters panel (Trace, Replay, Delete); `GET /dead`, `GET /dead/{id}/trace`, `POST /dead/{id}/replay`, `DELETE /dead/{id}`; `GET /agents` shows `queued` per agent.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| Messages stuck `pending` with a future `not_before` | Backoff or parking | Expected; they move when due. Parked work waits for its external agent. |
| Every message delivered twice | Two core processes on one database | Stop one (`pgrep -fl src.main`). |
| Redelivery after about 30 s | A handler took longer than `VISIBILITY_TIMEOUT` | Raise the timeout or speed up the handler; effects stay single through idempotency. |
| Dead letters with `malformed payload` | A row was written by hand or corrupted | Inspect, fix and replay, or delete. |
| Redis backend errors at start | Redis down or wrong `REDIS_URL` | Start Redis; nothing is lost from SQLite events. |
| `bus_messages` keeps growing | Done rows are kept for history | Delete old `done` rows during maintenance. |

## Backup and recovery

SQLite: copy `a2a.db`, `a2a.db-wal` and `a2a.db-shm` together while the core is stopped, or use `sqlite3 a2a.db ".backup copy.db"`. Redis: the AOF file in the `redis` volume. On restart, in-flight messages return to pending and delivery resumes (tested in `tests/test_reboot.py`).

## Scaling

The SQLite bus is for one process. The Redis bus allows several consumers per group in principle, but ownership across identical agents is an open item (`docs/TODO.md`).
