# a2a_layer: security

## Trust boundaries

- **Server side:** every agent endpoint accepts JSON-RPC from anyone who can reach its port. The card declares no `securitySchemes`, so there is no authentication or authorization. Binding to `127.0.0.1` (the default everywhere in this repo) is the only access control.
- **Client side:** `send_task` fetches the card from the given URL and sends to the interface it lists. The caller decides which URLs are trusted. For external agents that is whoever registered them (`POST /agents/external`).

## Data handled

The request text and the result text. Results are stored in plain text in the `results` table, keyed by message id, with no expiry.

## Input handling

- JSON-RPC parsing and message validation are done by the SDK. Protocol errors return JSON-RPC errors.
- The server passes text to the skill unchanged; each agent validates its own input (see each agent's SECURITY.md).
- Unexpected skill exceptions become a `FAILED` task with the exception text. That text can reveal internals to the caller.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Replay or duplicate delivery repeats an effect | Results stored by message id; a repeat returns the stored result. |
| Caller guesses another caller's message id and reads its result | None: ids are random UUIDs from the core, but any caller can send any id. |
| Spoofed agent at a registered URL | None beyond the card shape check at registration. |
| Slow or hanging agent ties up the caller | Client timeout (10 s default). |

## Gaps before production

- Declare a security scheme in the card (OAuth2 client credentials or mTLS) and check it in the server. Send credentials from the client.
- TLS on every agent endpoint, and verifying the agent's identity.
- Scope the idempotency key per caller (caller id + message id) and expire stored results.
- Return generic error text to callers and log the details instead.
- A persistent task store, so `input_required` tasks survive restarts.
