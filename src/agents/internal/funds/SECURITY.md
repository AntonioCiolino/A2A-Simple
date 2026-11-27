# funds: security

## Data handled

Account names (free text from the request) and balances. Treat both as financial data. Each change sends the account name, the amount and the new balance to the notifier, which shows them on the desktop.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.
- The account name comes straight from the request: any caller can read the effect on, and change, any account.

## Input handling

SQL uses parameters, so request text cannot change the query. Amounts are not capped and use floating point.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| SQL injection via the account name | Parameterized queries. |
| Unauthorized transfer | None: no caller identity. |
| Balance read by anyone | None: a balance check needs no identity, like every other request. |
| Balance shown in a desktop notification | Notifications are local to the machine; set `NOTIFY_DESKTOP=0` on the notifier where the screen is shared. |
| Lost update under concurrency | Run one instance (see OPERATIONS.md). |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Use integer cents or `Decimal` instead of `REAL`.
- Bind accounts to the caller's identity; add an audit log of every change.
- Make the update atomic (`BEGIN IMMEDIATE` or `UPDATE ... SET balance = balance + ?` with a check).
- Cap the amount per request.
- Restrict balance checks to the account owner, and decide whether balances belong in notifications at all.
