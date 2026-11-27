"""Orchestrator graphs on both buses: planner outcomes at the router, step events, mermaid doc.
Each test feeds the router from its own topic and reads the events table, so Redis runs never share state."""
import asyncio
import json
import uuid
from pathlib import Path
from src import config
from src.bus import topics
from src.orchestrator.graph import STEP_TOPIC, draw_mermaid
from src.orchestrator.planner import PlannerUnavailable, StubPlanner
from src.orchestrator.router import Router
from src.store import db
from tests.stubs import stub
async def until(cond, secs=8):
    for _ in range(int(secs / 0.05)):
        if cond():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")
class Run:
    """A router on a private topic; `published(topic)` / `dead(id)` read the events table."""
    def __init__(self, bus, conn, planner, topic, agent=None):
        self.bus, self.conn, self.topic, self.mid = bus, conn, topic, uuid.uuid4().hex
        self.router = Router(bus, conn, planner)
        bus.subscribe(topic, self.router.handle, "router")
        if agent:  # consume our own work.<agent> so nothing is left on a shared Redis for other tests
            bus.subscribe(topics.work(agent), lambda m: bus.ack(m.id), "sink")
    async def send(self, text):
        self.req = await self.bus.publish(self.topic, {"message_id": self.mid, "text": text})
    def published(self, topic):
        out = []
        for e in db.list_events(self.conn, 0, 100000):
            b = json.loads(e["body"] or "{}")
            if e["kind"] == "publish" and b.get("topic") == topic and b["payload"].get(
                    "message_id", b["payload"].get("request_id")) == self.mid:
                out.append(b["payload"])
        return out
    def dead(self):
        return [json.loads(e["body"]) for e in db.list_events(self.conn, 0, 100000) if e["kind"] == "dead" and e["ref_id"] == self.req]
async def drained(bus, *topic_list):
    for _ in range(100):
        if all([await bus.queued(t) == 0 for t in topic_list]):
            return True
        await asyncio.sleep(0.05)
    return False
async def test_planner_unreachable_parks_the_request_never_dead(make_bus, conn, topic, monkeypatch):
    monkeypatch.setattr(config, "PLANNER_PARK_RETRY", 0.2)
    bus = make_bus(max_retries=2)
    planner = StubPlanner(error=PlannerUnavailable("laya down"))
    agent = "g" + uuid.uuid4().hex[:6]
    db.put_agent(conn, agent, {"skills": ["grocery_price"]}, 1, "up")
    r = Run(bus, conn, planner, topic, agent)
    await bus.start()
    await r.send("price of milk")
    await asyncio.sleep(1.5)  # many park cycles, more than max_retries
    assert not r.dead() and await bus.queued(topic) == 1
    assert not r.published(topics.work(agent)) and not r.published(topics.FACTORY_CREATE)
    planner.error, planner.rules = None, {"milk": "grocery_price"}  # the planner comes back: same request routes
    await until(lambda: r.published(topics.work(agent)))
    assert await drained(bus, topic, topics.work(agent)) and not r.dead()
    db.set_agent_status(conn, agent, "down")
async def test_planner_returns_no_types_goes_dead_no_route_without_asking_factory(make_bus, conn, topic):
    bus = make_bus()
    r = Run(bus, conn, stub(), topic)
    await bus.start()
    await r.send("dance the tango")
    await until(lambda: r.dead())
    assert r.dead()[0]["error"] == "no_route"
    assert not r.published(topics.FACTORY_CREATE)
async def test_planned_type_without_agent_asks_factory_once_with_that_type(make_bus, conn, topic):
    bus = make_bus()
    r = Run(bus, conn, StubPlanner({"route": "route_call"}), topic)  # no route_call agent exists in this DB
    await bus.start()
    await r.send("route a call to bob")
    await until(lambda: r.dead())  # factory never answers: retried with backoff, then dead no_route
    assert r.dead()[0]["error"] == "no_route"
    [create] = r.published(topics.FACTORY_CREATE)
    assert create["skills"] == ["route_call"]
async def test_each_node_publishes_start_and_finish_step_events(make_bus, conn, topic):
    bus = make_bus()
    agent = "g" + uuid.uuid4().hex[:6]
    db.put_agent(conn, agent, {"skills": ["grocery_price"]}, 1, "up")
    r = Run(bus, conn, stub(), topic, agent)
    await bus.start()
    await r.send("price of milk")
    await until(lambda: r.published(topics.work(agent)))
    await until(lambda: len(r.published(STEP_TOPIC)) >= 8)
    assert STEP_TOPIC == "event.orchestrator.step"
    assert r.published(STEP_TOPIC) == [{"node": n, "phase": ph, "message_id": r.mid}
                                       for n in ("receive", "plan", "match", "dispatch") for ph in ("start", "finish")]
    assert await drained(bus, topic, topics.work(agent))  # acked once the run finished: nothing left behind
    db.set_agent_status(conn, agent, "down")
def test_mermaid_doc_is_current():
    doc = Path(__file__).parent.parent.joinpath("docs/orchestrator-graph.md").read_text()
    graphs = draw_mermaid()
    assert set(graphs) == {"router (request.new)", "delivery (work.*)"}
    for src in graphs.values():
        assert src.strip() in doc
