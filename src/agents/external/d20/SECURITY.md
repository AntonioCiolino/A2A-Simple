# d20: security

## Data handled

Only the request text and the roll. The roll is sent to `email_router` as the email body.

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.
- Outbound: registers itself with the core at `CORE_URL`, asks its registry for an agent tagged `email`, then calls it without credentials. Both must be trusted; anyone who can register an agent tagged `email` in the core could receive the rolls.

## Input handling

Dice counts and sides are capped (100 and 1000), so a request cannot make it roll millions of dice.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| Huge roll as denial of service | Count and side limits. |
| Peer lookup returns a hostile agent | Registration is an operator action; the reply is only appended as text. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Send credentials on the outbound A2A call and verify the peer (TLS).
- Make the email step asynchronous (push notification) so a slow peer does not hold the roll.
