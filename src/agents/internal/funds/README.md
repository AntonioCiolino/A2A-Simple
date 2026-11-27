# funds

Adds or removes money on a named account, and checks a balance. Balances are stored durably in the `funds` table. Every change is announced to the `notifier` agent over A2A.

Kind: **managed** (`src/agents/internal/funds/`): the factory starts it inside the core the first time a request needs it. Mock agent for the A2A demo.

## What it is, and why it is here

`funds` is a tiny pretend bank: it adds money to or takes money from a named account, and remembers every balance in its own database table. It is in the demo for one reason: **doing something twice must not count twice**.

The message bus promises that a message is delivered *at least* once. After a crash or a timeout the same "add 50 to alice" can arrive again. If the agent simply ran it again, alice would get 100. The A2A server in front of every agent remembers each message id and replays the stored answer instead of running the skill again, so the money moves once. `funds` is where that matters most, and its tests prove it.

It also shows agent to agent calls: after every change it asks the `notifier` (found by its `notify` tag) to show "Funds changed: 50.00 added to alice; balance is 50.00". The notification is best effort. If the notifier is down the money still moves and the reply is the same. A balance check changes nothing, so it sends nothing.

It also shows a normal "no": a request with no amount ("how do I open a bank account") is *rejected*, a polite answer, not an error.

## Examples

| Request | Reply |
|---|---|
| `add 50 to alice` | `alice balance is 50.00` |
| `remove 20 from alice` | `alice balance is 30.00` |
| `check alice's balance` | `alice balance is 30.00` (read only, no notification) |
| `check bob's balance` (no such account) | `no account named 'bob'` |
| `remove 100 from alice` | failed, not retryable: `insufficient funds in 'alice'` |
| `how do I open a bank account` | rejected: no amount and not a balance check |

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
