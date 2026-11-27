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
def events(conn, kind, ref):
    return [e for e in db.list_events(conn) if e["kind"] == kind and e["ref_id"] == ref]
async def test_ui_create_starts_an_agent_and_says_so(env):
    bus, f, _ = env
    await f.start()
    await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": "grocery prices", "request_id": "r1"})
    assert await until(lambda: events(f.conn, "create_done", "r1"))
    assert len([a for a in db.list_agents(f.conn) if a["status"] == "up"]) == 1
async def test_ui_create_reuses_a_live_agent_of_that_type(env):
    bus, f, _ = env
    first = await f.create_agent("grocery prices")
    await f.start()
    await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": "grocery prices", "request_id": "r2"})
    assert await until(lambda: events(f.conn, "create_reused", "r2"))
    assert '"' + first["agent_id"] + '"' in events(f.conn, "create_reused", "r2")[0]["body"]
    assert [a["id"] for a in db.list_agents(f.conn)] == [first["agent_id"]]  # no second instance
async def test_ui_create_with_no_fitting_type_reports_why(env):
    bus, f, _ = env
    await f.start()
    await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": "paint my fence", "request_id": "r3"})
    assert await until(lambda: events(f.conn, "create_failed", "r3"))
    assert db.list_agents(f.conn) == []
async def test_router_create_with_a_planned_type_always_starts_one(env):
    bus, f, _ = env
    await f.start()
    await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": "x", "request_id": "r4", "skills": ["funds"]})
    assert await until(lambda: events(f.conn, "create_done", "r4"))
async def test_factory_plans_with_card_examples(env):
    bus, f, _ = env
    seen = {}
    class Spy:
        async def plan(self, text, types, examples=None):
            seen.update(types=types, examples=examples)
            return []
    f.planner = Spy()
    await f.create_agent("anything")
    assert seen["examples"] and set(seen["examples"]) <= set(seen["types"]) and "funds" in seen["examples"]
async def test_core_agents_start_at_boot_once(db_path):
    """email_router is a core agent (AUTOSTART): booting starts one; a second boot reuses it instead of adding another."""
    bus = SqliteBus(db.connect(db_path), poll=0.05)
    f = Factory(bus, db_path, planner=stub(), autostart=True)
    await f.start()
    try:
        rows = [r for r in db.list_agents(f.conn) if r["id"].startswith("email_router-")]
        assert len(rows) == 1 and rows[0]["status"] == "up" and rows[0]["kind"] == "managed"
        status, text, _ = await send(f"http://127.0.0.1:{rows[0]['port']}", "m1", "email to sales")
        assert status == "completed" and text.startswith("email routed to sales")
        assert await f.start_core() == []  # already running: nothing new
    finally:
        await f.close()
        await bus.close()
async def test_delete_stops_and_removes_a_core_agent(env):
    bus, f, db_path = env
    await f.start()  # subscribes factory.delete
    info = await f.create_agent("x", ["grocery_price"])
    url = info["url"]
    await bus.publish(topics.FACTORY_DELETE, {"agent_id": info["agent_id"], "request_id": "r1"})
    for _ in range(100):
        if db.get_agent(f.conn, info["agent_id"]) is None:
            break
        await asyncio.sleep(0.05)
    assert db.get_agent(f.conn, info["agent_id"]) is None and info["agent_id"] not in f.live
    status, _, _ = await send(url, "m1", "price of milk")
    assert status == "unreachable"  # the server is gone
    assert await f.delete_agent("nope") is False
