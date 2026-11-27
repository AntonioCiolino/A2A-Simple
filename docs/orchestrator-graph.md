# Orchestrator graphs

Generated from `src.orchestrator.graph.draw_mermaid()` (a test fails if this file is stale). One LangGraph run
handles one bus message; the bus is the only source of truth and acks, retries and dead-letters after the run.
Each node publishes `event.orchestrator.step` `{node, phase: start|finish, message_id}` on the bus.
Dotted edges are conditional. Router: `plan` ends the run when the planner is unreachable (park) or returns
no type (dead `no_route`).

## router (request.new)

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	receive(receive)
	plan(plan)
	match(match)
	dispatch(dispatch)
	create_agent(create_agent)
	__end__([<p>__end__</p>]):::last
	__start__ --> receive;
	match -.-> create_agent;
	match -.-> dispatch;
	plan -.-> __end__;
	plan -.-> match;
	receive --> plan;
	create_agent --> __end__;
	dispatch --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

## delivery (work.*)

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	receive(receive)
	replay(replay)
	deliver(deliver)
	result(result)
	park(park)
	fail(fail)
	__end__([<p>__end__</p>]):::last
	__start__ --> receive;
	deliver -.-> fail;
	deliver -.-> park;
	deliver -.-> result;
	receive -.-> deliver;
	receive -.-> replay;
	fail --> __end__;
	park --> __end__;
	replay --> __end__;
	result --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
