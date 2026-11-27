# planner

Answers one question for the router: which agent type should handle this request? It returns a list with at most one type name, or an empty list for "no agent fits". It raises `PlannerUnavailable` for "ask again later" (down, timeout, unusable reply).

| File | Role |
|---|---|
| `base.py` | `Planner` interface, `PlannerUnavailable`, `post_json` (shared HTTP POST with `PLANNER_TIMEOUT`), `last_decision` (what the planner saw, for traces). |
| `cards.py` | `catalog(conn)`: agent types, descriptions and examples from the built-in Agent Cards plus the live card of every registered external agent. |
| `laya.py` | `LayaPlanner`: the local Laya classifier (`/v1/systemone`), variants A-E, ED. |
| `openai_compat.py` | `OpenAICompatPlanner`: any OpenAI-compatible `/chat/completions` (OpenAI, Ollama). |
| `cascade.py` | `CascadePlanner`: Laya first, OpenAI when Laya is unsure or says none. |
| `stub.py` | `StubPlanner`: substring rules, tests only. |
| `__init__.py` | `make_planner()` picks one from `PLANNER=laya\|openai\|cascade\|stub`. |

## Use

```python
from src.orchestrator.planner import make_planner, catalog
types, examples = await catalog(conn)
await make_planner().plan("price of milk", types, examples)   # ['grocery_price']
```

A new agent type needs no planner change: its card's description and `EXAMPLES` are the whole input.

## Test

```
uv run pytest tests/test_planner.py tests/test_planner_cards.py tests/test_cascade.py tests/test_routing_eval.py
uv run python -m tests.routing_eval.run C oai:<model> guess:<model> cascade:0.7    # accuracy eval, needs Laya / OpenAI
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md), [../../../docs/routing-eval.md](../../../docs/routing-eval.md) and the diagram `08-planner-cascade` in [../../../docs/diagrams/](../../../docs/diagrams/README.md).
