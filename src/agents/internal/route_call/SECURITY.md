# route_call: security

## Data handled

Only the request text. Phone numbers are fixed mock values.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.


## Input handling

Substring match only. No call is placed.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| Routing a call to an unintended destination | Only three fixed destinations exist. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Integrate a real telephony API with credentials from a vault, timeouts and retryable errors.
- Persist task state so a question survives restarts.
