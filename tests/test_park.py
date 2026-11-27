"""park(): pending with not_before, no attempt consumed. External-agent parking in delivery. Both bus backends."""
import json
import asyncio
import socket
import time
import types
import uuid
import uvicorn
import pytest
from src import config
from src.a2a_layer.server import build_app
from src.agents import all_agent_types
from src.bus import topics
from src.orchestrator.delivery import Delivery
from src.store import db
from tests.test_bus import Box, until


class Parker(Box):
    """Parks the first delivery for `delay` seconds, acks later ones."""
    def __init__(self, bus, delay):
        super().__init__(bus, "none")
        self.delay = delay

    async def __call__(self, msg):
        self.got.append(msg)
        if len(self.got) == 1:
            await self.bus.park(msg.id, time.time() + self.delay, "parked")
        else:
            await self.bus.ack(msg.id)


async def test_park_waits_not_before_and_keeps_attempts(make_bus, topic):
    bus = make_bus()
    box = Parker(bus, 0.4)
    bus.subscribe(topic, box, "g")
    await bus.start()
    t0 = time.time()
    await bus.publish(topic, {"a": 1})
    await until(lambda: box.got)
    await asyncio.sleep(0.2)
    assert len(box.got) == 1 and await bus.queued(topic) == 1  # still parked, not redelivered early
    await until(lambda: len(box.got) == 2, 3)
    assert time.time() - t0 >= 0.4
    assert box.got[1].attempts == 0 and box.got[1].id == box.got[0].id


async def test_repeated_park_never_dead_letters(make_bus, db_path, topic):
    bus = make_bus(max_retries=2)  # nack would kill it on the second failure
    box = Box(bus, "none")

    async def always(msg):
        box.got.append(msg)
        await bus.park(msg.id, time.time() + 0.05)
    bus.subscribe(topic, always, "g")
    await bus.start()
    await bus.publish(topic, {"a": 1})
    await until(lambda: len(box.got) >= 5, 5)
    assert all(m.attempts == 0 for m in box.got)
    c = db.connect(db_path)
    assert not [e for e in db.list_events(c) if e["kind"] == "dead"]
    c.close()


async def test_queued_counts_per_topic_and_drops_after_ack(make_bus, topic):
    bus = make_bus()
    other = topic + ".other"
    box = Parker(bus, 60)
    bus.subscribe(topic, box, "g")
    await bus.start()
    assert await bus.queued(topic) == 0
    await bus.publish(topic, {"a": 1})
    await until(lambda: box.got)
    await asyncio.sleep(0.1)
    await bus.publish(other, {"a": 2})  # nobody subscribes: waiting, but on another topic
    assert await bus.queued(topic) == 1 and await bus.queued(other) == 1
    assert await bus.queued("no.such.topic") == 0


async def test_park_unknown_id_is_a_noop(make_bus, topic):
    bus = make_bus()
    await bus.start()
    await bus.park("nope", time.time() + 1, "x")
    assert await bus.queued(topic) == 0


# --- delivery: external agents ---------------------------------------------------------

def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Ext:
    """An external agent: its own uvicorn server that the test can stop and restart on the same port."""
    def __init__(self, db_path, names, port):
        self.port, self.server, self.task = port, None, None
        spec = types.SimpleNamespace(name="ext", goal_prompt="t")
        self.app = build_app(spec, [s for s in all_agent_types() if s.NAME in names], f"http://127.0.0.1:{port}", db_path)

    async def start(self):
        self.server = uvicorn.Server(uvicorn.Config(self.app, port=self.port, log_level="warning"))
        self.task = asyncio.create_task(self.server.serve())
        while not self.server.started:
            await asyncio.sleep(0.02)

    async def stop(self):
        if self.server:
            self.server.should_exit = True
            await self.task
            self.server = None


@pytest.fixture
async def ext_env(make_bus, db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "EXTERNAL_PARK_RETRY", 0.1)
    bus = make_bus(max_retries=2)
    conn = db.connect(db_path)
    Delivery(bus, conn, timeout=1).start()
    await bus.start()
    port = free_port()
    agent_id = "ext" + uuid.uuid4().hex[:6]
    e = types.SimpleNamespace(bus=bus, conn=conn, port=port, id=agent_id, ext=Ext(db_path, ["grocery_price"], port))

    def register(kind="external"):
        db.put_agent(conn, agent_id, {"name": agent_id, "goal_prompt": "t", "skills": ["grocery_price"]}, None, "down",
                     kind, f"http://127.0.0.1:{port}")
    e.register = register

    async def send(text):
        mid = uuid.uuid4().hex
        bus_id = await bus.publish(topics.work(agent_id), {"message_id": mid, "task_id": mid, "text": text})
        e.mine.add(bus_id)
        return mid, bus_id
    e.send = send
    e.done = lambda mid: db.get_result(conn, "delivery:" + mid) is not None
    e.mine = set()  # bus ids this test published: a shared Redis may hold other tests' leftover work.* entries
    e.dead = lambda: [x for x in db.list_events(conn) if x["kind"] == "dead" and x["ref_id"] in e.mine]
    yield e
    await e.ext.stop()
    conn.close()


async def test_external_down_parks_without_dead_then_drains(ext_env):
    e = ext_env
    e.register()
    sent = [await e.send("price of milk") for _ in range(3)]
    await asyncio.sleep(1.5)  # many probes: with max_retries=2 a managed agent would be dead by now
    assert await e.bus.queued(topics.work(e.id)) == 3 and not e.dead()
    await e.ext.start()
    await until(lambda: all(e.done(m) for m, _ in sent), 8)
    assert await e.bus.queued(topics.work(e.id)) == 0 and not e.dead()


async def test_external_park_ttl_expiry_goes_dead(ext_env, monkeypatch):
    e = ext_env
    monkeypatch.setattr(config, "EXTERNAL_PARK_TTL", 0.3)
    e.register()
    _, bus_id = await e.send("price of milk")
    await until(lambda: [x for x in e.dead() if x["ref_id"] == bus_id], 5)
    assert await e.bus.queued(topics.work(e.id)) == 0


async def test_external_rejected_request_is_an_answer_not_a_dead_letter(ext_env):
    """grocery_price declines an unknown item: A2A TASK_STATE_REJECTED -> result 'rejected', acked, never dead."""
    e = ext_env
    e.register()
    await e.ext.start()
    mid, _ = await e.send("price of unobtainium")
    def result():  # the result.* publish event (both bus backends write events)
        for x in db.list_events(e.conn):
            b = json.loads(x["body"] or "{}")
            if x["kind"] == "publish" and b.get("topic", "").startswith("result.") and b["payload"].get("message_id") == mid:
                return b["payload"]
    await until(result, 5)
    assert result()["status"] == "rejected" and "can't help" in result()["text"] and not e.dead()


async def test_managed_unreachable_still_retries_then_dead(ext_env):
    e = ext_env
    e.register("managed")
    db.set_agent_status(e.conn, e.id, "up", e.port)  # managed row pointing at a dead port
    _, bus_id = await e.send("price of milk")
    await until(lambda: [x for x in e.dead() if x["ref_id"] == bus_id], 6)


async def test_old_database_gains_kind_and_url(tmp_path):
    import sqlite3
    p = str(tmp_path / "old.db")
    old = sqlite3.connect(p)
    old.execute("CREATE TABLE agents (id TEXT PRIMARY KEY, spec_json TEXT NOT NULL, port INTEGER, "
                "status TEXT NOT NULL DEFAULT 'down')")
    old.execute("INSERT INTO agents (id, spec_json, port, status) VALUES ('a', '{}', 9100, 'up')")
    old.commit()
    old.close()
    c = db.connect(p)
    a = db.get_agent(c, "a")
    assert a["kind"] == "managed" and a["url"] is None and a["port"] == 9100
    db.connect(p).close()  # migrating twice is harmless
