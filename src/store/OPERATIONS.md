# store: operations

## Configuration

`A2A_DB` (default `./a2a.db`). Tests use a temporary file per test.

## Files

`a2a.db` plus `a2a.db-wal` and `a2a.db-shm` while it is open (WAL mode). All three belong together.

## Backup and restore

- Online: `sqlite3 a2a.db ".backup backup.db"`.
- Offline: stop the core and external agents, then copy the three files.
- Restore: stop everything, replace the files, start the core. In-flight messages return to pending at boot.

## Inspection

```
sqlite3 a2a.db ".tables"
sqlite3 a2a.db "select kind, count(*) from events group by kind order by 2 desc"
sqlite3 a2a.db "select body from events where kind='plan' order by id desc limit 3"     # routing decisions
sqlite3 a2a.db "select id, kind, status, url from agents"
```

## Maintenance

Nothing is pruned automatically. `events`, done `bus_messages` and `results` grow with every request. To trim history, with the core stopped:
```
sqlite3 a2a.db "delete from events where ts < strftime('%s','now','-7 days'); delete from bus_messages where state='done'; vacuum;"
```
Deleting `results` rows removes the duplicate-delivery protection for those message ids. Only delete rows older than any possible redelivery.

## Failure modes

| Symptom | Cause | Action |
|---|---|---|
| `database is locked` | Long write or many writers | Retries are automatic via the bus; keep one core process. |
| `no such column: kind` | A very old database opened by an old build | Open it once with the current code; `connect()` adds the columns. |
| Disk full | Unpruned history | Prune as above. |
