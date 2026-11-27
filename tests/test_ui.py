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
