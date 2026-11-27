# d20

Rolls dice (`NdM+K`, advantage, disadvantage). It can also email the roll: it calls the `email_router` agent over A2A, which makes it the system's example of one agent talking to another.

Kind: **external** (`src/agents/external/d20/`). Mock agent for the A2A demo.

## Examples

| Request | Reply |
|---|---|
| `roll a d20` | `1d20: [14] = 14` |
| `roll 2d6+3` | `2d6+3: [4, 5] +3 = 12` |
| `roll a d20 with advantage` | `1d20 with advantage: [7, 15] -> 15 = 15` |
| `roll 2d6+3 and email it to sales` | `2d6+3: [4, 5] +3 = 12` and on the next line `email: email routed to sales (sales@example.com) [from: d20; to: -] (notification sent)` |
| `roll 1000d6` | failed, not retryable: `cannot roll 1000d6: up to 100 dice with 2-1000 sides` |

## Run

As its own A2A server:

```
uv run python -m src.agents.external d20 --port 9310
curl -s localhost:9310/.well-known/agent-card.json        # Agent Card
```

The core never starts it. Register the running process so the router can use it: `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9310"}'`, or use Launch in the UI's Agents panel.

## Test

```
uv run pytest src/agents/external/d20
```

`tests/test_d20.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
