# route_call

Mock phone-call routing: connects a call to sales, support or billing, and asks which one when the request does not say.

Kind: **managed** (`src/agents/internal/route_call/`): the factory starts it inside the core the first time a request needs it. Mock agent for the A2A demo.

## What it is, and why it is here

`route_call` pretends to connect a phone call to sales, support or billing. It is the demo's example of an agent that **asks a question back**.

Say "call my mother" and it cannot tell where the call should go, so instead of failing it answers with a question: "Which destination: sales, support, billing?" In A2A this is the `input_required` state. The UI shows a Reply button; your answer ("billing") goes back to the *same* A2A task, so the agent continues the conversation rather than starting over. If the answer still does not help, it declines instead of asking forever.

## Examples

| Request | Reply |
|---|---|
| `route call to sales` | `call routed to sales (+1-555-0100)` |
| `call my mother` | input_required: `Which destination should I route the call to: sales, support, billing?` |
| `(answer on the same task) billing` | `call routed to billing (+1-555-0102)` |

## Run

As its own A2A server:

```
uv run python -m src.agents.external route_call --port 9305
curl -s localhost:9305/.well-known/agent-card.json        # Agent Card
```

In the full system the factory starts it inside the core process (`uv run python -m src.main`) when the router first needs a `route_call` agent. To use a separately started copy instead, register it: `curl -X POST localhost:8000/agents/external -H 'content-type: application/json' -d '{"url":"http://127.0.0.1:9305"}'`.

## Test

```
uv run pytest src/agents/internal/route_call
```

`tests/test_route_call.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
