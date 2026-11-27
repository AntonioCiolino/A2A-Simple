# factory

Starts and supervises **managed** agents: each one is a uvicorn A2A server inside the core's asyncio loop, on its own port. It also health-checks **external** agents, but never starts or restarts them.

| File | Role |
|---|---|
| `spec.py` | `AgentSpec(name, goal_prompt, skills)`: what an agent is; stored as JSON in `agents.spec_json`. |
| `factory.py` | `Factory`: create, stop, respawn, restore at boot, health loop, and the `factory.create` consumer. |

## Use

```python
factory = Factory(bus, db_path)
await factory.start()                                  # restore stored agents, subscribe factory.create, start health loop
info = await factory.create_agent("price of milk")     # plans the type, spawns it: {agent_id, name, url, skills}
await factory.stop_agent(info["agent_id"])
```

Over the bus: `factory.create {goal_prompt, request_id, skills?}`. From the router it carries the planned type; from the UI's Create agent it carries only a goal, and a live agent of the planned type is reused instead of starting a second one.

It can only start the types in `src/agents/core/` (always, at boot) and `src/agents/internal/` (on demand). It cannot create a new capability.

## Test

```
uv run pytest tests/test_factory.py tests/test_reboot.py
```

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md).
