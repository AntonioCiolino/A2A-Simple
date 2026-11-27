"""Orchestrator unit tests: routing by planned agent type and result publishing."""
import json
from src.bus import topics
from src.bus.bus import Message
from src.orchestrator.router import find_agent
from src.store import db
from tests.stubs import stub
def test_find_agent_matches_live_agent_by_planned_type(conn):
    db.put_agent(conn, "g", {"skills": ["grocery_price"]}, 1, "up")
    db.put_agent(conn, "f", {"skills": ["funds"]}, 2, "down")
    assert find_agent(conn, ["grocery_price"]) == "g"
    assert find_agent(conn, ["funds"]) is None  # funds agent is down
    assert find_agent(conn, []) is None
async def test_router_publishes_work_for_matching_agent(make_bus, conn):
    from src.orchestrator.router import Router
    bus = make_bus()
    db.put_agent(conn, "g", {"skills": ["grocery_price"]}, 1, "up")
    Router(bus, conn, stub()).start()
    got = []
    async def sink(msg: Message):
        got.append(msg.payload)
        await bus.ack(msg.id)
    bus.subscribe("work.*", sink, "sink")
    await bus.start()
    await bus.publish(topics.REQUEST_NEW, {"message_id": "m1", "text": "price of milk"})
    import asyncio
    for _ in range(100):
        if got:
            break
        await asyncio.sleep(0.05)
    assert got == [{"message_id": "m1", "task_id": "m1", "text": "price of milk"}]
