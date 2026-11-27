# email_router

Picks the team mailbox (sales, support, billing, legal, hr) for an email, from the request and an optional from/to/body envelope, and announces each routed email by calling the `notifier` agent over A2A (agent to agent), which shows the desktop notification.

Kind: **core** (`src/agents/core/email_router/`). The factory starts one at boot, so other agents, such as the d20 add-on, can always reach it. Mock agent for the A2A demo.

## What it is, and why it is here

`email_router` decides which team mailbox an email belongs in (sales, support, billing, legal or hr), using the team you name, the "to" address, or words in the message like "invoice" or "contract". No email is actually sent: it is a stand-in for a real mail service.

It is a **core** agent: it starts with the system and is always there, because other agents rely on it. The d20 add-on asks it to deliver dice rolls. Nobody tells d20 where `email_router` lives: d20 asks the core's registry "who has the email capability?" and gets back `email_router`'s Agent Card. Then the two agents talk to each other directly over A2A, without the bus. This is the demo's clearest picture of agents finding and calling each other.

After routing, it calls the `notifier` agent, again directly over A2A, so the routed email pops up on screen. One request therefore becomes a visible chain: core -> d20 -> email_router -> notifier.

## Examples

| Request | Reply |
|---|---|
| `send an email to sales` | `email routed to sales (sales@example.com) (notified)` |
| `route this email {"from": "Jo <jo@x.com>", "to": "legal@acme.com"}` | `email routed to legal (legal@example.com) [from: jo@x.com; to: legal@acme.com] (notified)` |
| `route this email: my invoice is wrong` | `email routed to billing (billing@example.com)` |
| `route this email {"from": "a@x.com"}` | input_required: `Which team should this email go to: sales, support, billing, legal, hr?` |

## Run

As its own A2A server:

```
uv run python -m src.agents.external email_router --port 9311   # standalone, e.g. for testing
curl -s localhost:9311/.well-known/agent-card.json        # Agent Card
```

In the full system you do not start it: `uv run python -m src.main` boots one inside the core (set `A2A_AUTOSTART=0` to skip). It shows up under Core agents in the UI.

## Test

```
uv run pytest src/agents/core/email_router
```

`tests/test_email_router.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
