# bus: security

## Trust boundaries

- The bus is internal to the core process. Only core components publish and subscribe; nothing outside the process talks to it directly.
- The UI's HTTP API is the outside entry point that publishes (`POST /messages`, `POST /agents`, replay and delete of dead letters). Anyone who can reach the UI port can do those (see `src/ui/SECURITY.md`).
- SQLite backend: whoever can read or write `a2a.db` can read or change every message. Redis backend: whoever can reach Redis can, too. No Redis password or TLS is configured in `docker-compose.yml`.

## Data handled

Full request text, agent replies and error messages, stored in plain text in `bus_messages` and `events` (and in Redis streams), with no expiry.

## Input handling

- Payloads are JSON-serialized by the bus; SQL uses parameters.
- A payload that cannot be parsed is dead-lettered, never executed or crashing the loop.
- Topic names come from code, not from users. Agent ids in `work.<agent_id>` come from the agents table.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Lost messages on crash | Stored before `publish` returns; Redis AOF with `appendfsync always`. |
| Poison message blocks delivery | Attempts are counted; after `MAX_RETRIES` it is a dead letter. |
| Duplicate processing | At-least-once by design; consumers are idempotent on `message_id`. |
| Tampering with stored messages | File system permissions on `a2a.db`; none for Redis yet. |

## Gaps before production

- Redis: `requirepass` or ACLs, TLS, and binding to a private network.
- Encrypt or redact sensitive payloads at rest, and set retention for done messages and events.
- Restrict file permissions on `a2a.db` to the service user.
- Rate-limit publishes from the UI.
