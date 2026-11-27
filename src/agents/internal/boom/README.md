# boom

Fails on purpose so the system's sad paths (retry, backoff, dead letters) can be shown and tested.

Kind: **internal** (`src/agents/internal/boom/`). Mock agent for the A2A demo.

## Examples

| Request | Reply |
|---|---|
| `boom` | failed, not retryable: `fatal:boom (fatal)` |
| `boom retry` | failed, retryable: `retryable:boom (retryable)` |
| `flaky job` | failed twice (retryable), then `flaky succeeded after retries` |

## Run

As its own A2A server:

```
uv run python -m src.agents.external boom --port 9301
curl -s localhost:9301/.well-known/agent-card.json        # Agent Card
```

In the full system the factory starts it inside the core process (`uv run python -m src.main`) when the router first needs a `boom` agent. To use a separately started copy instead, register it: `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9301"}'`.

## Test

```
uv run pytest src/agents/internal/boom
```

`tests/test_boom.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
