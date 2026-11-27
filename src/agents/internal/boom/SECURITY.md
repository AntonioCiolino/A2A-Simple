# boom: security

## Data handled

Only the request text, kept in memory as a key of the flaky counter.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.


## Input handling

Any text is accepted. The flaky counter grows by one key per distinct `flaky` text until that text succeeds.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| Memory growth from many distinct `flaky` texts | None yet: demo only. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Never deploy outside a demo or test environment: it exists to fail.
- Cap or expire the flaky counter.
