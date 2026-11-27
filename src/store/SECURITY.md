# store: security

## Data handled

Everything the system sees: request text, agent replies, error messages, agent URLs, plan decisions with planner probabilities, plus agent data such as account balances (`funds`). All in plain text.

## Trust boundaries

The database is a local file. Any process or user with read access to `a2a.db` sees all data; with write access it can change message state, balances or agent URLs (and so redirect traffic to another endpoint).

## Input handling

All queries use parameters. The only dynamic SQL is the column migration in `connect()`, which uses fixed column names from the code.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| SQL injection | Parameterized queries. |
| Reading sensitive history | File permissions only. |
| Tampering with agent URLs | File permissions only. |
| Data loss on crash | WAL mode and a commit per write. |

## Gaps before production

- `chmod 600 a2a.db*` owned by the service user, or move to a managed database with access control.
- Encryption at rest for sensitive tables (SQLCipher or disk encryption).
- Retention policies for `events`, `bus_messages` and `results`.
- Keep agent-owned data out of the core database.
