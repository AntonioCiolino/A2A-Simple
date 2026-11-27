# email_router

Picks the team mailbox (sales, support, billing, legal, hr) for an email, from the request and an optional from/to/body envelope, and shows a real macOS notification for each routed email.

Kind: **internal, core** (`src/agents/internal/email_router/`). The factory starts one at boot (`AUTOSTART = True`), so other agents, such as the d20 add-on, can always reach it. Mock agent for the A2A demo.

## Examples

| Request | Reply |
|---|---|
| `send an email to sales` | `email routed to sales (sales@example.com)` |
| `route this email {"from": "Jo <jo@x.com>", "to": "legal@acme.com"}` | `email routed to legal (legal@example.com) [from: jo@x.com; to: legal@acme.com]` |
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
uv run pytest src/agents/internal/email_router
```

`tests/test_email_router.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
