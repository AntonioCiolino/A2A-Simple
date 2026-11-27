# email_router: security

## Data handled

Email addresses and body text from the envelope. They appear in the reply, in the stored `results` row and in the desktop notification (visible on screen and in Notification Center).

## Trust boundaries

- Requests arrive over A2A JSON-RPC from the core's delivery step, or from anyone who can reach the port. There is **no authentication**: the Agent Card declares no security scheme.
- The process binds to `127.0.0.1` by default, which limits callers to the local machine.
- Starts a local `osascript` process per routed email when notifications are on.

## Input handling

The envelope is parsed with `json.loads` and only the `from`, `to` and `body` keys are kept, as strings. Notification text goes to `osascript` as arguments through `create_subprocess_exec` (no shell), so quotes or AppleScript in the body cannot run code.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Duplicate delivery repeats an effect | Results stored by message id; a redelivered message returns the stored result. |
| Unauthenticated caller on the network | Bind to localhost (default). |
| AppleScript or shell injection through the body | Arguments, not script text; no shell. Tested. |
| Sensitive email content on a shared screen | Set `EMAIL_NOTIFY=0`. |
| Notification flood | None yet: one per request. |

## Gaps before production

- Add authentication (an A2A security scheme such as OAuth2 or mTLS) and authorization per caller.
- Serve over TLS.
- Send real email through a provider (SES, SMTP) with credentials from a vault, plus bounce and retry handling.
- Validate addresses (RFC 5322) and cap body size.
- Rate-limit notifications.
