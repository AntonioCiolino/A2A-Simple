# bus

The durable message bus that connects the core's components (UI, router, delivery, factory). It is the single source of truth for message state: retry, backoff, parking and dead letters all live here, never in the callers.

| File | Role |
|---|---|
| `bus.py` | `Bus` interface, `Message` dataclass, `make_bus()` (picks the backend from `BUS_BACKEND`). |
| `sqlite_bus.py` | `SqliteBus`, the default and reference backend: one table, readable with plain SQL. |
| `redis_bus.py` | `RedisBus`: Redis Streams with consumer groups; attempts, backoff and dead letters written by our code. |
| `topics.py` | Topic names and their payload contracts. |

## Interface

```python
bus = make_bus()
bus.subscribe("work.*", handler, group="delivery")   # `*` only on the last segment
await bus.start()                                   # boot recovery, then delivery starts
mid = await bus.publish("request.new", {"message_id": "...", "text": "price of milk"}, key="...")
await bus.ack(mid) | await bus.nack(mid, "why", retryable=True) | await bus.park(mid, not_before, "why")
await bus.queued("work.agent-1"); await bus.replay_dead(mid); await bus.delete_dead(mid)
```

Handlers receive a `Message(id, topic, key, payload, attempts, created_at)` and must end it with ack, nack or park. A handler that raises is nacked as retryable.

## Topics

| Topic | Payload | Publisher -> consumer group |
|---|---|---|
| `request.new` | `{message_id, text, reply_to?}` | UI -> `router` |
| `work.<agent_id>` | `{message_id, task_id, text, a2a_task_id?, a2a_context_id?}` | router -> `delivery` |
| `factory.create` | `{goal_prompt, request_id, skills?}` | router, UI -> `factory` |
| `factory.delete` | `{agent_id, request_id}` | UI -> `factory` |
| `result.<task_id>` | `{message_id, status, text}` | delivery -> `ui` |
| `agent.up`, `agent.down` | `{agent_id, ...}` | factory |
| `event.orchestrator.step` | `{node, phase, message_id}` | orchestrator graphs |

## Test

```
uv run pytest tests/test_bus.py tests/test_reboot.py tests/test_park.py
```

The bus tests are parametrized over both backends. Redis cases are skipped when no Redis answers at `REDIS_URL`.

See [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [SECURITY.md](SECURITY.md) and the diagrams `02-bus-topics` and `06-bus-message-states` in [../../docs/diagrams/](../../docs/diagrams/README.md).
