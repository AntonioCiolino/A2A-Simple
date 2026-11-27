import asyncio
import httpx
import pytest
from src.a2a_layer.client import send
from src.bus import topics
from src.bus.sqlite_bus import SqliteBus
from src.factory.factory import Factory
from tests.stubs import stub
from src.store import db
async def card(url):
    async with httpx.AsyncClient() as http:
        return (await http.get(url + "/.well-known/agent-card.json")).json()
async def until(pred, t=5):
    for _ in range(int(t / 0.05)):
        if pred():
            return True
        await asyncio.sleep(0.05)
    return False
@pytest.fixture
async def env(db_path):
    bus = SqliteBus(db.connect(db_path), poll=0.05, backoff_base=0.05)
    f = Factory(bus, db_path, health_interval=0.2, planner=stub())
    await bus.start()
    yield bus, f, db_path
    await f.close()
    await bus.close()
async def test_create_uses_the_planner_unless_skills_are_given(env):
    bus, f, _ = env
    class Boom:
        async def plan(self, text, types):
            raise AssertionError("planner must not be called")
    f.planner = Boom()
    info = await f.create_agent("anything", skills=["grocery_price"])
    assert info["skills"] == ["grocery_price"]
async def test_factory_create_message(env):
    bus, f, _ = env
    ups = []
    async def on_up(m):
        ups.append(m.payload)
        await bus.ack(m.id)
    bus.subscribe(topics.AGENT_UP, on_up, "t")
    await f.start()
    await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": "create an agent that looks up grocery prices", "request_id": "r1"})
    assert await until(lambda: ups)
    info = ups[-1]
    assert "grocery_price" in [s["id"] for s in (await card(info["url"]))["skills"]]
    assert (await send(info["url"], "m1", "price of milk"))[0] == "completed"
async def test_no_match_creates_nothing(env):
    bus, f, db_path = env
    await f.start()
    mid = await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": "zzz qqq", "request_id": "r2"})
    assert await until(lambda: db.get_message(f.conn, mid)["state"] == "done")
    assert db.list_agents(f.conn) == []
    assert not [m for m in db.list_messages(f.conn) if m["topic"] == topics.AGENT_UP]
async def test_restore_all_after_reopen(env):
    bus, f, db_path = env
    info = await f.create_agent("grocery prices")
    await f.close()
    bus2 = SqliteBus(db.connect(db_path))
    f2 = Factory(bus2, db_path, planner=stub())
    try:
        [back] = await f2.restore_all()
        assert back["agent_id"] == info["agent_id"]
        assert (await send(back["url"], "m2", "price of eggs"))[0] == "completed"
    finally:
        await f2.close()
        await bus2.close()
async def test_stop_and_respawn(env):
    bus, f, _ = env
    info = await f.create_agent("grocery prices")
    await f.stop_agent(info["agent_id"])
    assert (await send(info["url"], "m3", "price of milk"))[0] == "unreachable"
    back = await f.respawn(info["agent_id"])
    assert (await send(back["url"], "m3", "price of milk"))[0] == "completed"
async def test_health_check_respawns_dead_agent(env):
    bus, f, _ = env
    info = await f.create_agent("grocery prices")
    server, task = f.live[info["agent_id"]]
    server.should_exit = True  # simulate a crash: the factory still thinks it is up
    await task
    assert await f.health_check() == [info["agent_id"]]
    assert (await send(info["url"], "m4", "price of milk"))[0] == "completed"
