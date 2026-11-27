# boom

Fails on purpose so the system's sad paths (retry, backoff, dead letters) can be shown and tested.

Kind: **managed** (`src/agents/internal/boom/`): the factory starts it inside the core the first time a request needs it. Mock agent for the A2A demo.

## What it is, and why it is here

`boom` is an agent whose only job is to fail. That sounds useless, but a messaging system is judged by what happens when things go wrong, and real agents fail at random moments, which makes failures hard to show on stage. `boom` fails on command, in three ways:

- **Fatal** ("boom"): the request can never succeed. The system should give up straight away and put the message in the dead-letter list, where a person can look at it.
- **Retryable** ("boom retry"): a temporary problem, like a network blip. The system should try again a few times, waiting longer each time, and only then give up.
- **Flaky** ("flaky job"): fails twice, then works. This shows that retries actually rescue a request, instead of only delaying the failure.

Watch the graph and the Dead letters panel while you send these, to see retry, backoff and dead letters happen.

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
