"""Router: request.new -> work.<agent_id>, or ask the factory for a new agent and wait for it.
One LangGraph run per message: receive -> plan -> match -> dispatch | create_agent.
A reply (`reply_to` = the message an agent answered with input_required) skips planning: it goes back to that agent,
on the same A2A task and context (multi-turn)."""
import json
import time
from src import config
from src.bus import topics
from src.bus.bus import Bus, Message
from src.store import db
from . import graph as g
from .planner import PlannerUnavailable, catalog, make_planner
from .planner.base import last_decision
from .delivery import conversation_key
def find_agent(conn, wanted: list[str]) -> str | None:
    """Id of the first live agent that serves one of the wanted agent types (None if none).
    A down external agent still matches: delivery parks its messages until it is back."""
    for row in db.list_agents(conn):
        if (row["status"] != "down" or row["kind"] == "external") and set(wanted) & set(json.loads(row["spec_json"]).get("skills", [])):
            return row["id"]
    return None
class Router:
    def __init__(self, bus: Bus, conn, planner=None):
        self.bus, self.conn, self.planner = bus, conn, planner or make_planner()
        nodes = {"receive": self.receive, "plan": self.plan, "match": self.match,
                 "dispatch": self.dispatch, "create_agent": self.create_agent}
        self.graph = g.build(bus, nodes, [("receive", "plan"), ("dispatch", g.END), ("create_agent", g.END)], {
            "plan": (lambda s: g.END if "action" in s else "match", ["match", g.END]),
            "match": (lambda s: "dispatch" if s["agent_id"] else "create_agent", ["dispatch", "create_agent"]),
        })
    def start(self) -> None:
        self.bus.subscribe(topics.REQUEST_NEW, self.handle, "router")
    async def handle(self, msg: Message) -> None:
        await g.run(self.bus, self.graph, msg)
    async def receive(self, s):
        return {"mid": s["msg"].payload["message_id"], "text": s["msg"].payload["text"]}
    async def plan(self, s):
        reply_to = s["msg"].payload.get("reply_to")
        conv = json.loads(db.get_result(self.conn, conversation_key(reply_to)) or "null") if reply_to else None
        if conv and db.get_agent(self.conn, conv["agent_id"]):
            db.add_event(self.conn, "plan", s["mid"], {"planner": "conversation", "choice": conv["agent_id"], "reply_to": reply_to})
            return {"types": ["(reply)"], "conv": conv}
        last_decision.set(None)
        try:
            types = await self.planner.plan(s["text"], *await catalog(self.conn))
        except PlannerUnavailable as e:  # stay queued on the bus, no attempt consumed
            db.add_event(self.conn, "planner_unavailable", s["msg"].id, {"error": str(e)})
            return {"action": ("park", time.time() + config.PLANNER_PARK_RETRY, f"planner unavailable: {e}")}
        if last_decision.get():  # keep what the planner saw, so a dead letter can be explained later (GET /dead/<id>/trace)
            db.add_event(self.conn, "plan", s["mid"], {**last_decision.get(), "chosen": types})
        return {"types": types} if types else {"action": ("nack", "no_route", False)}
    async def match(self, s):
        if s.get("conv"):
            return {"agent_id": s["conv"]["agent_id"]}
        return {"agent_id": find_agent(self.conn, s["types"])}
    async def dispatch(self, s):
        conv = s.get("conv") or {}
        extra = {"a2a_task_id": conv["task_id"], "a2a_context_id": conv["context_id"]} if conv else {}
        await self.bus.publish(topics.work(s["agent_id"]), {"message_id": s["mid"], "task_id": s["mid"], "text": s["text"], **extra}, key=s["mid"])
        return {"action": ("ack",)}
    async def create_agent(self, s):
        if s["msg"].attempts == 0:  # ask once; later redeliveries only wait for agent.up (a row in agents)
            await self.bus.publish(topics.FACTORY_CREATE, {"goal_prompt": s["text"], "request_id": s["mid"], "skills": s["types"]}, key=s["mid"])
        # Redelivered with backoff. If the factory never delivers a matching agent the bus dead-letters it.
        return {"action": ("nack", "no_route", True)}
