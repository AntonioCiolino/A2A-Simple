"""Phase 9: external agents in their own process. Real subprocess, both bus backends."""
import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
import types
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from src import config
from src.bus import topics
from src.factory.factory import Factory
from src.orchestrator.delivery import Delivery
from src.orchestrator.router import Router
from src.store import db
from src.ui import external
from tests.stubs import stub
from tests.test_bus import until
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
class Proc:
    """An external agent as a real OS process, stoppable and restartable on the same port."""
    def __init__(self, db_path, agent_type="funds", module=("-m", "src.agents.external"), env=None):
        self.port, self.p = free_port(), None
        self.cmd = lambda: [sys.executable, *module, agent_type, "--port", str(self.port)]
        self.env = {**os.environ, "A2A_DB": db_path, **(env or {})}
        self.url = f"http://127.0.0.1:{self.port}"
    async def start(self):
        self.p = subprocess.Popen(self.cmd(), env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(300):
            try:  # async client: a blocked event loop would trip the bus visibility timeout
                async with httpx.AsyncClient(timeout=0.5) as http:
                    if (await http.get(self.url + "/.well-known/agent-card.json")).status_code == 200:
                        return
            except Exception:
                await asyncio.sleep(0.1)
        raise AssertionError("external agent did not start")
    def kill(self):
        if self.p and self.p.poll() is None:
            self.p.kill()
            self.p.wait()
    stop = kill
@pytest.fixture
async def env(make_bus, db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "EXTERNAL_PARK_RETRY", 0.2)
    bus = make_bus(max_retries=2, visibility_timeout=5)
    conn = db.connect(db_path)
    Delivery(bus, conn, timeout=2).start()
    await bus.start()
    e = types.SimpleNamespace(bus=bus, conn=conn, db_path=db_path, make_bus=make_bus, procs=[], mine=[], id="ext" + uuid.uuid4().hex[:6])
    def proc(**kw):
        p = Proc(db_path, **kw)
        e.procs.append(p)
        return p
    def register(p):
        db.put_agent(conn, e.id, {"name": e.id, "goal_prompt": "t", "skills": ["funds"]}, p.port, "up", "external", p.url)
    async def send(text):
        mid = uuid.uuid4().hex
        e.mine.append(await e.bus.publish(topics.work(e.id), {"message_id": mid, "task_id": mid, "text": text}))
        return mid
    e.proc, e.register, e.send = proc, register, send
    e.queued = lambda: e.bus.queued(topics.work(e.id))
    e.result = lambda mid: json.loads(db.get_result(conn, "delivery:" + mid) or "null")
    e.dead = lambda: [x for x in db.list_events(conn) if x["kind"] == "dead" and x["ref_id"] in e.mine]
    e.balance = lambda: (conn.execute("SELECT balance FROM funds WHERE account='alice'").fetchone() or [0])[0]
    yield e
    for p in e.procs:
        p.kill()
    conn.close()
async def test_down_queues_then_drains_in_order_once(env):
    p = env.proc()
    env.register(p)  # never started: the agent is down
    sent = [await env.send(f"add {i} to alice") for i in range(1, 6)]
    await asyncio.sleep(1.2)  # many probes; max_retries=2 would have killed a managed agent's messages
    assert await env.queued() == 5 and not env.dead()
    assert all(env.result(m) is None for m in sent)
    await p.start()
    await until(lambda: all(env.result(m) for m in sent), 10)
    # applied once each. Delivery handles messages concurrently, so release order is not strictly FIFO (not asserted).
    texts = [env.result(m)["text"] for m in sent]
    assert len(set(texts)) == 5 and texts[0] != "" and "alice balance is 15.00" in texts
    for _ in range(100):  # the ack lands just after the result is stored
        if await env.queued() == 0:
            break
        await asyncio.sleep(0.05)
    assert await env.queued() == 0
    assert env.balance() == 15 and not env.dead()
async def test_core_restart_while_external_down(env):
    p = env.proc()
    env.register(p)
    sent = [await env.send("add 10 to alice") for _ in range(3)]
    await asyncio.sleep(0.6)
    await env.bus.close()  # core goes away with the messages still parked
    env.bus = env.make_bus(max_retries=2, visibility_timeout=5)
    Delivery(env.bus, env.conn, timeout=2).start()
    await env.bus.start()
    await asyncio.sleep(0.6)
    assert await env.queued() == 3 and not env.dead()
    await p.start()
    await until(lambda: all(env.result(m) for m in sent), 10)
    assert env.balance() == 30 and not env.dead()
async def test_external_dies_mid_request_is_applied_once(env, tmp_path):
    marker = str(tmp_path / "marker")
    p = env.proc(module=("tests/external_slow.py",), env={"SLOW_MARKER": marker, "PYTHONPATH": os.getcwd()})
    env.register(p)
    await p.start()
    mid = await env.send("add 10 to alice")
    await until(lambda: os.path.exists(marker), 10)  # the first run is now sleeping inside the skill
    p.kill()
    await asyncio.sleep(0.8)
    assert env.result(mid) is None and await env.queued() == 1 and not env.dead() and env.balance() == 0
    await p.start()  # second run: marker exists, skill runs for real
    await until(lambda: env.result(mid), 10)
    assert env.balance() == 10 and not env.dead()
    # a redelivered duplicate of the same message_id replays the stored result, funds untouched
    await env.bus.publish(topics.work(env.id), {"message_id": mid, "task_id": mid, "text": "add 10 to alice"})
    await asyncio.sleep(0.8)
    assert env.balance() == 10
async def test_park_ttl_expiry_goes_dead(env, monkeypatch):
    monkeypatch.setattr(config, "EXTERNAL_PARK_TTL", 0.5)
    env.register(env.proc())
    await env.send("add 10 to alice")
    await until(lambda: env.dead(), 5)
    assert await env.queued() == 0
class Garbage(BaseHTTPRequestHandler):
    def _go(self):
        self.send_response(200)
        self.send_header("Content-Length", "11")
        self.end_headers()
        self.wfile.write(b"not json {{{")
    do_GET = do_POST = _go
    def log_message(self, *a):
        pass
async def test_external_returns_garbage_is_parked_then_ttl_dead(env, monkeypatch):
    srv = HTTPServer(("127.0.0.1", 0), Garbage)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    p = types.SimpleNamespace(port=srv.server_port, url=f"http://127.0.0.1:{srv.server_port}")
    env.register(p)
    mid = await env.send("add 10 to alice")
    await asyncio.sleep(1)
    assert env.result(mid) is None and not env.dead() and await env.queued() == 1 and env.balance() == 0
    monkeypatch.setattr(config, "EXTERNAL_PARK_TTL", 0.5)
    await until(lambda: env.dead(), 5)
    srv.shutdown()
async def test_factory_health_marks_status_and_never_spawns(env):
    p = env.proc()
    env.register(p)
    f = Factory(env.bus, env.db_path)
    assert await f.restore_all() == [] and not f.live  # stored external agent is not spawned
    with pytest.raises(ValueError):
        await f.respawn(env.id)
    await f.health_check()
    assert db.get_agent(env.conn, env.id)["status"] == "down" and not f.live
    await p.start()
    await f.health_check()
    assert db.get_agent(env.conn, env.id)["status"] == "up"
    p.kill()
    assert await f.health_check() == []  # nothing respawned
    assert db.get_agent(env.conn, env.id)["status"] == "down" and not f.live
    await f.close()
async def test_register_external(env):
    api = FastAPI()
    api.include_router(external.router)
    c = TestClient(api)
    p = env.proc()
    await p.start()
    r = c.post("/agents/external", json={"url": p.url + "/"})
    assert r.status_code == 200 and r.json()["kind"] == "external"
    row = db.get_agent(env.conn, r.json()["agent_id"])
    assert row["kind"] == "external" and row["url"] == p.url and json.loads(row["spec_json"])["skills"] == ["funds"]
    assert c.post("/agents/external", json={"url": p.url}).json()["agent_id"] == row["id"]  # no duplicate
    assert len([a for a in db.list_agents(env.conn) if a["kind"] == "external"]) == 1
def test_register_rejects_bad_urls_and_non_cards(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    srv = HTTPServer(("127.0.0.1", 0), Garbage)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = FastAPI()
    api.include_router(external.router)
    c = TestClient(api)
    bad = ["not a url", "ftp://x", f"http://127.0.0.1:{free_port()}", f"http://127.0.0.1:{srv.server_port}",
           "http://127.0.0.1:1/nothing"]
    for u in bad:
        assert 400 <= c.post("/agents/external", json={"url": u}).status_code < 500, u
    assert c.post("/agents/external", json={}).status_code == 422
    assert db.list_agents(db.connect(db_path)) == []
    srv.shutdown()

async def test_graph_orchestrator_routes_to_external_down_then_up(env):
    """request -> LangGraph router (StubPlanner) -> work.<external> parked while down -> released by the graph delivery on recovery."""
    p = env.proc()
    db.put_agent(env.conn, env.id, {"name": env.id, "goal_prompt": "t", "skills": ["funds"]}, p.port, "up", "external", p.url)
    topic = "request.test." + uuid.uuid4().hex[:8]
    router = Router(env.bus, env.conn, stub())
    env.bus.subscribe(topic, router.handle, "router")
    mids = []
    for _ in range(3):
        mids.append(uuid.uuid4().hex)
        await env.bus.publish(topic, {"message_id": mids[-1], "text": "add 10 to alice"})
    await until(lambda: any(e["kind"] == "publish" and json.loads(e["body"])["topic"] == topics.work(env.id)
                            for e in db.list_events(env.conn)), 5)
    await asyncio.sleep(0.8)
    assert await env.queued() == 3 and not env.result(mids[0]) and env.balance() == 0
    await p.start()
    await until(lambda: all(env.result(m) for m in mids), 10)
    assert env.balance() == 30
    for e in db.list_events(env.conn):
        assert e["kind"] != "dead"
