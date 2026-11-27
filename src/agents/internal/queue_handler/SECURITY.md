# queue_handler: security

## Data handled

Item text from requests, stored indefinitely.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.
- Any caller can enqueue and any caller can drain everyone's items.

## Input handling

Parameterized SQL. Item length is not capped.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| SQL injection via the item | Parameterized queries. |
| One caller drains another's items | None: one shared queue, no identity. |
| Disk fill from large or many items | None yet. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Per-caller queues and authorization.
- Size and count limits; retention for done rows.
- Atomic claim on drain.
