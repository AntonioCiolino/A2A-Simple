# grocery_price: security

## Data handled

Only the request text; nothing is stored except the reply in the shared `results` table.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.


## Input handling

Substring match only; the text is echoed back in the rejection message.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| Reflected text in replies | Replies are plain text; clients must not render them as HTML. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Replace the constant table with a real price source, with timeouts and a retryable error when it is down.
