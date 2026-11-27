# email_router: security

## Data handled

Email addresses and body text from the envelope. They appear in the reply and the stored `results` row, and are sent to the notifier agent, which shows them on screen.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.
- Outbound: one A2A call per routed email to the agent tagged `notify` in the core registry, without credentials. Anyone who can register an agent with that tag could receive email contents.

## Input handling

The envelope is parsed with `json.loads` and only the `from`, `to` and `body` keys are kept, as strings. Notification text is sent to the notifier as JSON; the notifier passes it to `osascript` as arguments (see its SECURITY.md).

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| Email content sent to a hostile agent tagged `notify` | Registration is an operator action; allow-list before production. |
| Sensitive email content on a shared screen | Set `NOTIFY_DESKTOP=0` for the notifier. |
| Notification flood | None yet: one per request. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Send real email through a provider (SES, SMTP) with credentials from a vault, plus bounce and retry handling.
- Validate addresses (RFC 5322) and cap body size.
- Rate-limit notifications.
