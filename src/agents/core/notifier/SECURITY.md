# notifier: security

## Data handled

The title and body it is asked to show: for email notifications, sender address and email body. They appear on screen, in Notification Center, in the stored `results` row and in the `a2a` trace events.

## Trust boundaries

- Requests arrive over A2A from the core or from other agents (`email_router`), or from anyone who can reach its port. **No authentication**: any local caller can make the desktop show text.
- Binds to `127.0.0.1`.
- Starts one local `osascript` process per notification.

## Input handling

- JSON is parsed with `json.loads`; only `title` and `body` are used, as strings, capped at 100 and 500 characters.
- Text is passed to `osascript` as `argv` through `create_subprocess_exec` (no shell); the AppleScript itself is a fixed string. Quotes, `do shell script` or newlines in the text cannot run code (tested).

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| AppleScript or shell injection | Text as arguments, fixed script, no shell. Tested. |
| Spoofed notifications by a local caller | None: no caller authentication. |
| Notification flood | None yet. |
| Sensitive text on a shared screen | `NOTIFY_DESKTOP=0`. |

## Gaps before production

- Authenticate callers and allow-list which agents may notify.
- Rate-limit per caller.
- Use a real notification service (APNs, a chat webhook) with credentials from a vault, instead of the local desktop.
