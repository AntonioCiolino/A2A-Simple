"""LangGraph plumbing for the orchestrator. LangGraph is only used here and in router.py / delivery.py.
The bus is the only source of truth: no checkpointer, one graph run per bus message, and the bus message is
acked, nacked or parked only after the run has finished (retry, backoff and dead-letter stay in the bus)."""
from typing import Any, TypedDict
from langgraph.graph import END, START, StateGraph
from src.bus import topics
from src.bus.bus import Bus, Message
STEP_TOPIC = topics.EVENT + "orchestrator.step"  # {node, phase: 'start'|'finish', message_id}
class State(TypedDict, total=False):
    msg: Message
    action: tuple  # ("ack",) | ("nack", reason, retryable) | ("park", not_before, reason), applied after the run
    commit: Any  # optional sync callable run just before the bus operation
    mid: str
    text: str
    types: list
    agent_id: str | None
    stored: str | None
    key: str
    status: str
    out: str
    retryable: bool
    external: bool
    park: bool
    a2a: dict  # delivery: A2A task/context/agent of the answer
    conv: dict  # router: the input_required task a reply continues
def build(bus: Bus, nodes: dict, edges: list[tuple], branches: dict[str, tuple]):
    """nodes: name -> async fn(state) -> partial state. edges: (src, dst). branches: src -> (route_fn, [dst, ...])."""
    g = StateGraph(State)
    for name, fn in nodes.items():
        g.add_node(name, _traced(bus, name, fn))
    g.add_edge(START, next(iter(nodes)))
    for a, b in edges:
        g.add_edge(a, b)
    for a, (route, dsts) in branches.items():
        g.add_conditional_edges(a, route, {d: d for d in dsts})
    return g.compile()  # no checkpointer
def _traced(bus: Bus, name: str, fn):
    async def node(state: State) -> dict[str, Any]:
        payload = state["msg"].payload
        mid = payload.get("message_id") if isinstance(payload, dict) else None
        await bus.publish(STEP_TOPIC, {"node": name, "phase": "start", "message_id": mid})
        out = await fn(state)
        await bus.publish(STEP_TOPIC, {"node": name, "phase": "finish", "message_id": mid})
        return out
    return node
async def run(bus: Bus, graph, msg: Message) -> None:
    """One graph run for one bus message, then the bus operation the run decided on."""
    out = await graph.ainvoke({"msg": msg})
    action = out["action"]
    if "commit" in out:  # a durable write that must sit next to the ack (no await in between)
        out["commit"]()
    if action[0] == "ack":
        await bus.ack(msg.id)
    elif action[0] == "nack":
        await bus.nack(msg.id, action[1], action[2])
    else:
        await bus.park(msg.id, action[1], action[2])
def draw_mermaid() -> dict[str, str]:
    """Mermaid source of both orchestrator graphs, by name (generated into docs/orchestrator-graph.md)."""
    from .delivery import Delivery
    from .planner import StubPlanner
    from .router import Router
    return {"router (request.new)": Router(None, None, StubPlanner()).graph.get_graph().draw_mermaid(),
            "delivery (work.*)": Delivery(None, None).graph.get_graph().draw_mermaid()}
