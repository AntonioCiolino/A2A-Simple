# grocery_price

Looks up the price of a grocery item in a fixed price table.

Kind: **internal** (`src/agents/internal/grocery_price/`). Mock agent for the A2A demo.

## Examples

| Request | Reply |
|---|---|
| `price of milk` | `milk costs $1.20` |
| `how much is a loaf of bread` | `bread costs $2.50` |
| `price of gold` | rejected: `I only know grocery prices for milk, bread, eggs, apple, cheese; ...` |

## Run

As its own A2A server:

```
uv run python -m src.agents.external grocery_price --port 9303
curl -s localhost:9303/.well-known/agent-card.json        # Agent Card
```

In the full system the factory starts it inside the core process (`uv run python -m src.main`) when the router first needs a `grocery_price` agent. To use a separately started copy instead, register it: `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9303"}'`.

## Test

```
uv run pytest src/agents/internal/grocery_price
```

`tests/test_grocery_price.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
