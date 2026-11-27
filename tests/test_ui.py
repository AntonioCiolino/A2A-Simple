import json
import httpx
import pytest
from src.bus.sqlite_bus import SqliteBus
from src.store import db
from src.ui.app import create_app


@pytest.fixture
async def client(db_path):
    bus = SqliteBus(db.connect(db_path))
    app = create_app(bus)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        c.bus = bus
        yield c
    await bus.close()


def parse(text):
    return [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ")]


async def test_post_message_appears_in_events(client):
    mid = (await client.post("/messages", json={"text": "price of milk"})).json()["message_id"]
    events = parse((await client.get("/events", params={"once": True})).text)
    ev = next(e for e in events if e["kind"] == "publish" and "request.new" in e["body"])
    assert mid in ev["body"]
    later = parse((await client.get("/events", params={"once": True, "since": ev["id"]})).text)
    assert all(e["id"] > ev["id"] for e in later)


async def test_agents_and_create(client):
    db.put_agent(client.bus.conn, "a1", {"name": "a1", "skills": ["funds"]}, 9100, "up")
    agents = (await client.get("/agents")).json()
    assert agents[0]["id"] == "a1" and agents[0]["spec"]["skills"] == ["funds"]
    await client.post("/agents", json={"goal_prompt": "get grocery prices"})
    assert [m["topic"] for m in db.list_messages(client.bus.conn)] == ["factory.create"]


async def test_dead_and_replay(client):
    bus = client.bus
    mid = await bus.publish("nobody.home", {"x": 1})
    await bus.nack(mid, "boom", retryable=False)
    dead = (await client.get("/dead")).json()
    assert [d["id"] for d in dead] == [mid] and dead[0]["last_error"] == "boom"
    assert (await client.post(f"/dead/{mid}/replay")).status_code == 200
    assert (await client.get("/dead")).json() == []
    assert (await client.post(f"/dead/{mid}/replay")).status_code == 404


async def test_index(client):
    r = await client.get("/")
    assert r.status_code == 200 and "Dead letters" in r.text
async def test_topology_stub_shape(client):
    r = (await client.get("/topology")).json()
    assert {n["id"] for n in r["nodes"]} == {"ui", "bus", "orchestrator", "factory"} and r["links"]
async def test_agents_report_kind_status_queued(client):
    db.put_agent(client.bus.conn, "a1", {"name": "a1", "skills": ["funds"]}, 9100, "up")
    db.put_agent(client.bus.conn, "x1", {"name": "x1", "skills": ["funds"]}, None, "down", "external", "http://127.0.0.1:9300")
    await client.bus.publish("work.x1", {"message_id": "m", "task_id": "m", "text": "t"})
    agents = {a["id"]: a for a in (await client.get("/agents")).json()}
    assert (agents["a1"]["kind"], agents["a1"]["queued"]) == ("managed", 0)
    assert (agents["x1"]["kind"], agents["x1"]["url"], agents["x1"]["status"], agents["x1"]["queued"]) == \
        ("external", "http://127.0.0.1:9300", "down", 1)
async def test_register_external_rejects_bad_url_and_body(client):
    assert (await client.post("/agents/external", json={"url": "http://x"})).status_code == 400
    assert (await client.post("/agents/external", json={})).status_code == 422
async def test_dead_letter_trace_lists_its_events_in_order(client):
    conn = client.bus.conn
    db.insert_message(conn, "request.new", "m1", {"message_id": "m1", "text": "paint"}, "bus1")
    db.add_event(conn, "publish", "bus1", {"topic": "request.new", "payload": {"message_id": "m1", "text": "paint"}})
    db.add_event(conn, "publish", "s1", {"topic": "event.orchestrator.step", "payload": {"node": "plan", "phase": "start", "message_id": "m1"}})
    db.add_event(conn, "plan", "m1", {"choice": "none", "confidence": 0.7, "chosen": []})
    db.set_state(conn, "bus1", "dead", "no_route", 1)
    db.add_event(conn, "dead", "bus1", {"error": "no_route"})
    db.add_event(conn, "publish", "other", {"topic": "request.new", "payload": {"message_id": "zz", "text": "x"}})  # unrelated
    t = (await client.get("/dead/bus1/trace")).json()
    assert t["message"]["last_error"] == "no_route" and t["message"]["state"] == "dead"
    assert [e["kind"] for e in t["events"]] == ["publish", "publish", "plan", "dead"]
    assert (await client.get("/dead/nope/trace")).status_code == 404
async def test_delete_dead_letter_endpoint(client):
    conn = client.bus.conn
    db.insert_message(conn, "request.new", "m1", {"message_id": "m1", "text": "x"}, "d1")
    db.set_state(conn, "d1", "dead", "no_route", 1)
    db.insert_message(conn, "request.new", "m2", {"message_id": "m2", "text": "y"}, "live1")
    assert (await client.delete("/dead/d1")).status_code == 200
    assert (await client.get("/dead")).json() == [] and db.get_message(conn, "d1") is None
    assert (await client.delete("/dead/d1")).status_code == 404
    assert (await client.delete("/dead/live1")).status_code == 404 and db.get_message(conn, "live1")  # only dead letters
async def test_ui_consumes_results_so_they_do_not_stay_pending(client):
    from src.ui.app import consume_results
    from tests.test_bus import until
    bus = client.bus
    consume_results(bus)
    await bus.start()
    mid = await bus.publish("result.t1", {"message_id": "m1", "status": "done", "text": "cheese costs $4.75"})
    await until(lambda: db.get_message(bus.conn, mid)["state"] == "done")
async def test_catalog_enumerates_every_type_with_card_and_instances(client):
    db.put_agent(client.bus.conn, "grocery_price-1", {"skills": ["grocery_price"]}, 9100, "up")
    db.put_agent(client.bus.conn, "ext-d20-1", {"skills": ["d20"]}, 9310, "down", "external", "http://127.0.0.1:9310")
    types = {t["name"]: t for t in (await client.get("/catalog")).json()["types"]}
    assert {"grocery_price", "route_call", "funds", "queue_handler", "boom", "email_router", "d20"} <= set(types)
    assert types["d20"]["home"] == "add-on" and types["email_router"]["home"] == "core" and types["email_router"]["autostart"]
    assert types["email_router"]["tags"] == ["email"] and "email" in types["email_router"]["card"]["skills"][0]["tags"]
    assert [i["id"] for i in types["grocery_price"]["instances"]] == ["grocery_price-1"]
    assert types["d20"]["instances"][0]["status"] == "down"  # down instances are listed too
    assert types["funds"]["instances"] == []                  # a type with no instance is still enumerated
async def test_start_core_agent_by_type_and_reject_add_ons(client):
    r = (await client.post("/agents", json={"type": "funds"})).json()
    m = [x for x in db.list_messages(client.bus.conn) if x["topic"] == "factory.create"][-1]
    assert json.loads(m["payload"])["skills"] == ["funds"] and json.loads(m["payload"])["request_id"] == r["request_id"]
    assert (await client.post("/agents", json={"type": "d20"})).status_code == 400   # add-ons go through launch
    assert (await client.post("/agents", json={})).status_code == 400
async def test_delete_core_agent_goes_to_the_factory(client):
    db.put_agent(client.bus.conn, "funds-1", {"skills": ["funds"]}, 9100, "up")
    db.put_agent(client.bus.conn, "ext-1", {"skills": ["d20"]}, 9310, "up", "external", "http://127.0.0.1:9310")
    assert (await client.delete("/agents/funds-1")).json()["note"] == "deleting"
    assert [json.loads(m["payload"])["agent_id"] for m in db.list_messages(client.bus.conn) if m["topic"] == "factory.delete"] == ["funds-1"]
    assert (await client.delete("/agents/ext-1")).status_code == 404 and (await client.delete("/agents/nope")).status_code == 404
