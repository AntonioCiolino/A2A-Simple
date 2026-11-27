# funds

Adds or removes money on a named account. Balances are stored durably in the `funds` table.

Kind: **internal** (`src/agents/internal/funds/`). Mock agent for the A2A demo.

## Examples

| Request | Reply |
|---|---|
| `add 50 to alice` | `alice balance is 50.00` |
| `remove 20 from alice` | `alice balance is 30.00` |
| `remove 100 from alice` | failed, not retryable: `insufficient funds in 'alice'` |
| `how do I open a bank account` | rejected: no amount in the request |

## Run

As its own A2A server:

```
uv run python -m src.agents.external funds --port 9302
curl -s localhost:9302/.well-known/agent-card.json        # Agent Card
```

In the full system the factory starts it inside the core process (`uv run python -m src.main`) when the router first needs a `funds` agent. To use a separately started copy instead, register it: `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9302"}'`.

## Test

```
uv run pytest src/agents/internal/funds
```

`tests/test_funds.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
