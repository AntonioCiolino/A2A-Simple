# Todo (parked, not for the current build)

- [ ] **Message ownership across equal agents.** If more than one agent instance can handle the same message (same type, several instances, or managed plus external), two of them may take it and apply its effect twice. The component that takes a message off the bus must own it for the agent group: one claim per message (for example a claim keyed on `message_id` plus agent type, or a per-type queue with a consumer group so exactly one instance receives each message), with the claim released on ack, nack or park timeout. Idempotency on `message_id` already protects effects, but not duplicated work or ordering. Decide the claim model, then add tests with 2 and 3 identical agents under load, a crash of the claim holder mid-message, and a park/release race.
- [ ] Parked external-agent messages are released by a 5 second park timer and are not strictly FIFO; the bus has no release operation. Add one if order matters.
- [ ] Multi-step requests ("A then B") need an ordering step in the planner (deferred in Phase 10).
- [ ] 3D graph view (`3d-force-graph`) on the same `/topology` and events data.
- [ ] Podman instead of Docker for Redis (compose file should work as is; test it).
- [ ] Try a Qwen model as the router (`PLANNER=openai`, OpenAI-compatible server) and compare it with Laya on the routing eval (`uv run python -m tests.routing_eval.run`). Laya variant C scores 88% held-out at ~61 ms: fast, but not good enough routing quality. Measure accuracy, negative rejection and latency against that baseline; see `docs/routing-eval.md`.
