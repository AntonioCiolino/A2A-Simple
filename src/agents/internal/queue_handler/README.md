# queue_handler

A durable FIFO queue: `enqueue <item>` stores an item, `drain` returns all pending items in order and marks them done.

Kind: **managed** (`src/agents/internal/queue_handler/`): the factory starts it inside the core the first time a request needs it. Mock agent for the A2A demo.

## What it is, and why it is here

`queue_handler` keeps a simple to-do list: "enqueue buy tickets" adds an item, "drain" hands back every waiting item, oldest first, and empties the list. The items live in the agent's own table, so they survive a restart.

It is **not** the system's message bus, even though both deal with queues. The bus is the core's internal plumbing; this is an ordinary agent that happens to store a list. It is here to show an agent with its own durable state, separate from the core, and that a redelivered "enqueue" message adds the item only once.

## Examples

| Request | Reply |
|---|---|
| `enqueue buy tickets` | `enqueued: buy tickets` |
| `queue: call the plumber` | `enqueued: call the plumber` |
| `drain` | `drained 2: buy tickets; call the plumber` |
| `what time is it` | rejected |

## Run

As its own A2A server:

```
uv run python -m src.agents.external queue_handler --port 9304
curl -s localhost:9304/.well-known/agent-card.json        # Agent Card
```

In the full system the factory starts it inside the core process (`uv run python -m src.main`) when the router first needs a `queue_handler` agent. To use a separately started copy instead, register it: `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9304"}'`.

## Test

```
uv run pytest src/agents/internal/queue_handler
```

`tests/test_queue_handler.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
