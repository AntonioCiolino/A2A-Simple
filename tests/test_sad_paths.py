"""Sad paths over the SQLite bus and real A2A servers: retry, dead-letter, no route, duplicates, replay."""
import asyncio
import json
import socket
import types
import uvicorn
import pytest
from src.a2a_layer.server import build_app
from src.bus import topics
from src.bus.sqlite_bus import SqliteBus
from src.orchestrator.delivery import Delivery
from src.orchestrator.router import Router
from src import config
from src.agents import all_agent_types
from src.store import db
from tests.stubs import stub
def skills(*names):
    return [s for s in all_agent_types() if s.NAME in names]
async def wait_for(cond, secs=8):
    for _ in range(int(secs / 0.05)):
        if cond():
            return
        await asyncio.sleep(0.05)
    raise AssertionError("timed out")
class Env:
    def __init__(self, db_path):
        self.db_path = db_path
        self.conn = db.connect(db_path)
        self.bus = SqliteBus(db.connect(db_path), max_retries=3, backoff_base=0.05, visibility_timeout=5, poll=0.05)
        Router(self.bus, self.conn, stub()).start()
        Delivery(self.bus, self.conn, timeout=2).start()
        self.servers = []
    async def start_agent(self, agent_id, names, port=0):
        sock = socket.socket()
        sock.bind(("127.0.0.1", port))
        port = sock.getsockname()[1]
        spec = types.SimpleNamespace(name=agent_id, goal_prompt="test")
        app = build_app(spec, skills(*names), url=f"http://127.0.0.1:{port}", db_path=self.db_path)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started:
            await asyncio.sleep(0.02)
        self.servers.append((server, task))
        db.put_agent(self.conn, agent_id, {"name": agent_id, "goal_prompt": "t", "skills": list(names)}, port, "up")
        return port
    async def stop_agents(self):
        for server, task in self.servers:
            server.should_exit = True
            await task
        self.servers = []
    def state(self, topic_prefix):
        return [(m["state"], m["last_error"], m["attempts"]) for m in db.list_messages(self.conn)
                if m["topic"].startswith(topic_prefix)]
    def results(self):
        return [json.loads(m["payload"]) for m in db.list_messages(self.conn) if m["topic"].startswith(topics.RESULT)]
    async def request(self, mid, text):
        await self.bus.publish(topics.REQUEST_NEW, {"message_id": mid, "text": text})
@pytest.fixture
async def env(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)  # funds agent opens the default DB
    e = Env(db_path)
    await e.bus.start()
    yield e
    await e.bus.close()
    await e.stop_agents()
async def test_happy_path(env):
    await env.start_agent("a1", ["grocery_price"])
    await env.request("m1", "price of milk")
    await wait_for(lambda: any(r["status"] == "done" for r in env.results()))
    assert env.state("request.")[0][0] == "done" and env.state("work.")[0][0] == "done"
async def test_fatal_skill_error_goes_straight_to_dead(env):
    await env.start_agent("a1", ["boom"])
    await env.request("m1", "throw a fatal error")
    await wait_for(lambda: env.state("work.") and env.state("work.")[0][0] == "dead")
    state, err, attempts = env.state("work.")[0]
    assert attempts == 1 and err.startswith("fatal:")
    assert env.results()[-1]["status"] == "dead"
async def test_retryable_skill_error_is_retried_then_dead(env):
    await env.start_agent("a1", ["boom"])
    await env.request("m1", "retry this")
    await wait_for(lambda: env.state("work.") and env.state("work.")[0][0] == "dead")
    assert env.state("work.")[0][2] == 3
    assert [r["status"] for r in env.results()] == ["failed", "failed", "dead"]
async def test_agent_down_retries_then_succeeds_when_it_returns(env):
    port = await env.start_agent("a1", ["grocery_price"])
    await env.stop_agents()
    await env.request("m1", "price of milk")
    await wait_for(lambda: env.state("work.") and env.state("work.")[0][2] >= 1)  # failed at least once
    await env.start_agent("a1", ["grocery_price"], port)
    await wait_for(lambda: env.state("work.")[0][0] == "done")
    assert env.results()[-1]["status"] == "done"
async def test_agent_down_dead_letter_then_replay(env):
    port = await env.start_agent("a1", ["grocery_price"])
    await env.stop_agents()
    await env.request("m1", "price of milk")
    await wait_for(lambda: env.state("work.") and env.state("work.")[0][0] == "dead")
    assert env.state("work.")[0][1].startswith("unreachable") or "Error" in env.state("work.")[0][1]
    await env.start_agent("a1", ["grocery_price"], port)
    dead = db.list_messages(env.conn, "dead")[0]
    await env.bus.replay_dead(dead["id"])
    await wait_for(lambda: env.state("work.")[0][0] == "done")
    assert env.results()[-1]["status"] == "done"
async def test_no_route_goes_dead_and_asks_factory_once(env):
    await env.request("m1", "something nobody can do")
    await wait_for(lambda: env.state("request.") and env.state("request.")[0][0] == "dead")
    assert env.state("request.")[0][1] == "no_route"
    assert len(env.state("factory.create")) == 1
async def test_factory_stub_creates_agent_and_request_completes(env):
    async def stub_factory(msg):
        await env.start_agent("new1", ["grocery_price"])
        await env.bus.publish(topics.AGENT_UP, {"agent_id": "new1", "name": "new1", "url": "", "skills": ["grocery_price"]})
        await env.bus.ack(msg.id)
    env.bus.subscribe(topics.FACTORY_CREATE, stub_factory, "factory")
    await env.request("m1", "price of milk")
    await wait_for(lambda: any(r["status"] == "done" for r in env.results()))
async def test_duplicate_delivery_is_idempotent(env):
    await env.start_agent("a1", ["funds"])
    work = {"message_id": "dup1", "task_id": "dup1", "text": "add 10 to alice"}
    await env.bus.publish(topics.work("a1"), work)
    await env.bus.publish(topics.work("a1"), work)  # same message_id again
    await wait_for(lambda: len(env.state("work.")) == 2 and all(s[0] == "done" for s in env.state("work.")))
    assert len(env.results()) == 2 and env.results()[0] == env.results()[1]
    assert db.connect(env.db_path).execute("SELECT balance FROM funds WHERE account='alice'").fetchone()[0] == 10
