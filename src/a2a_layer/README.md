# a2a_layer

The only code in the system that imports the A2A SDK (`a2a-sdk`). Everything else talks to agents through these three files, so a protocol or SDK change stays here.

| File | Role |
|---|---|
| `card.py` | `make_card(spec, skills, url)`: the Agent Card, including the retry extension (`RETRY_EXTENSION`). |
| `server.py` | `build_app(spec, skills, url, db_path)`: a Starlette app serving the card and the JSON-RPC endpoint; `SkillExecutor` runs the agent's `run()` and maps the outcome to a task state. |
| `client.py` | `send_task(url, message_id, text, timeout, task_id, context_id)`: send one message and report how the task ended as `{status, text, retryable, task_id, context_id}`. |

## Use

```python
from src.a2a_layer.server import build_app          # serve an agent
from src.a2a_layer.client import send_task          # call an agent
r = await send_task("http://127.0.0.1:9310", "msg-1", "roll 2d6")
# {'status': 'completed', 'text': '2d6: [3, 5] = 8', 'retryable': False, 'task_id': ..., 'context_id': ...}
```

Users: the factory and the agent runner (`build_app`), orchestrator delivery and agents that call other agents, such as d20 (`send_task`), and planner/cards.py (card fields).

## Test

```
uv run pytest tests/test_a2a_layer.py tests/test_protocol.py
```

Every agent's contract test (`src/agents/testkit.py`) also goes through this layer.

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), and the A2A specification: https://a2a-protocol.org/latest/specification/.
