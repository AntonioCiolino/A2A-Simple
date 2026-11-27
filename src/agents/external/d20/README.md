# d20

Rolls dice (`NdM+K`, advantage, disadvantage). It can also email the roll: it calls the `email_router` agent over A2A, which makes it the system's example of one agent talking to another.

Kind: **external** (`src/agents/external/d20/`). Mock agent for the A2A demo.

## What it is, and why it is here

`d20` rolls dice ("roll 2d6+3", "roll a d20 with advantage"). It is the demo's **add-on**: it is not part of the core and nothing starts it automatically. You launch it as its own program, the way a third party would plug a new agent into an existing system.

Three things happen that show how A2A agents find each other:

1. **It introduces itself.** On start-up it registers with the core by sending its own address. The core reads its Agent Card, its public description of what it can do, and from then on the router can send it dice requests.
2. **It announces every roll.** After a plain roll it asks the core's registry for an agent with the "notify" capability and sends it the result over A2A, so the roll pops up on screen and the graph shows a dot going from d20 to the notifier.
3. **It finds a colleague.** When you say "...and email it to sales", d20 asks the core's registry for an agent with the "email" capability, gets `email_router`'s card, and calls it directly over A2A. The bus is not involved: d20 is a client of `email_router`, exactly as the core is a client of d20. `email_router` then notifies, so an emailed roll still pops up once.

If the notifier or `email_router` is missing or broken, you still get your roll, with a note saying what was not sent. The agent that makes the call owns that failure.

## Examples

| Request | Reply |
|---|---|
| `roll a d20` | `1d20: [14] = 14` and on the next line `notified` (a desktop notification shows the roll) |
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

The core never starts it. Once serving, it registers itself with the core at `CORE_URL` (default `http://127.0.0.1:8000`), so the router can use it right away; `--no-register` skips that. Launch in the UI's Agents panel does the same.

## Test

```
uv run pytest src/agents/external/d20
```

`tests/test_d20.py` holds unit tests of `run()` and the A2A contract over a real process (`src/agents/testkit.py`).

## Extend

Edit `run()` in `agent.py`. Keep `NAME`, `DESCRIPTION`, `EXAMPLES` and `run` exported from `__init__.py`. `EXAMPLES` are published in the Agent Card and steer routing. Update ARCHITECTURE.md and the tests with the change.

See also: [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the shared conventions in [../../README.md](../../README.md).
