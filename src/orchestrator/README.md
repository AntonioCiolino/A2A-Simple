# orchestrator

Turns a request into work for one agent and turns the agent's answer into a result. Two small LangGraphs, each one run per bus message:

| File | Graph | Consumes -> produces |
|---|---|---|
| `router.py` | `receive -> plan -> match -> dispatch \| create_agent` | `request.new` -> `work.<agent_id>` (or `factory.create`) |
| `delivery.py` | `receive -> replay \| deliver -> result \| park \| fail` | `work.<agent_id>` -> A2A call -> `result.<task_id>` |
| `graph.py` | LangGraph plumbing: build, step events, run, `draw_mermaid()` | |
| `planner/` | Which agent type fits a request (its own layer, see [planner/README.md](planner/README.md)) | |

LangGraph is used only in this folder.

## Use

```python
Router(bus, conn).start()      # subscribes request.new, group "router"
Delivery(bus, conn).start()    # subscribes work.*, group "delivery"
```

`src/main.py` starts both after the factory and before `bus.start()`.

## Test

```
uv run pytest tests/test_orchestrator.py tests/test_orchestrator_graph.py tests/test_sad_paths.py tests/test_negative.py tests/test_park.py tests/test_protocol.py
```

`tests/test_orchestrator_graph.py` also fails when [../../docs/orchestrator-graph.md](../../docs/orchestrator-graph.md) is out of date with the code.

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md).
