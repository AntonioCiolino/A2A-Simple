# ui: security

## Trust boundaries

The HTTP API is the system's front door. It binds to `127.0.0.1` and has **no authentication, CSRF protection or rate limiting**. Anyone who can reach the port can send requests, create and launch agents, register any URL as an agent, stop or delete agents, and replay or delete dead letters.

## Controls in place

| Concern | Control |
|---|---|
| Launch running arbitrary code | `type` must be a registered agent type; the command is a fixed argument list (no shell). |
| Bad ports | 1024-65535 and not in use. |
| Killing an unrelated process | Stop only kills a pid from our pidfile that is still a `src.agents.external` process; pid reuse and stale files are checked. |
| Registering a non-agent | The URL must be http(s) and serve a valid Agent Card. |
| Path traversal on static files | `/static/{name}` serves a fixed allow-list. |

## Known issue: script injection in the Dead letters panel

`static/index.html` builds the Dead letters list and the Trace view with `innerHTML`, inserting the message payload (which holds the user's request text), `last_error` and event bodies without escaping. (The Agents panel escapes every value and uses data attributes instead of inline script.) A request such as `<img src=x onerror=alert(1)>` that ends up as a dead letter runs as script when the panel is opened. Fix: build those elements with `textContent`, or escape the values (`&`, `<`, `>`, `"`, `'`) before insertion. Until then, do not expose the UI beyond localhost.

## Registry

`GET /registry` tells any caller every live agent's URL and skills. Combined with open registration, a hostile process could register an agent with a popular tag and receive other agents' traffic. Allow-list registrations before exposing this.

## Data handled

Everything in the events feed: request text, replies, errors, plan decisions. `GET /events` streams it all to any client.

## Gaps before production

- Authentication (for example OIDC) and roles: read-only viewers vs operators who launch, stop and replay.
- CSRF protection for state-changing requests, and a strict CORS policy.
- An allow-list for external agent URLs (registering a URL makes the core send user requests there).
- Rate limits on `POST /messages` and launch.
- TLS when served beyond localhost; security headers (CSP).
