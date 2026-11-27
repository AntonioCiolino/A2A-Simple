"""Negative tests: bad input and failures must end in done or dead, never a 5xx, a hang or a silent drop."""
import asyncio
import json
import socket

import httpx
import pytest
import uvicorn

from src import config
from src.agents import AgentError
from src.agents.internal.funds.agent import run as funds_run
from src.agents.internal.queue_handler.agent import run as queue_run
from src.bus.sqlite_bus import SqliteBus
from src.factory.factory import Factory
from src.orchestrator import router as router_mod
from src.orchestrator.delivery import Delivery
from src.orchestrator.router import Router
from src.store import db
from src.ui.app import create_app
from tests.stubs import stub
from tests.test_bus import Box, until
from tests.test_sad_paths import Env, wait_for

# ---------- API ----------


@pytest.fixture
async def client(db_path):
    bus = SqliteBus(db.connect(db_path))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(bus)), base_url="http://t") as c:
        c.bus = bus
        yield c
    await bus.close()


@pytest.mark.parametrize("kw", [
    {"json": {}},                                   # missing field
    {"json": {"text": 5}},                          # wrong type
    {"json": {"text": None}},
    {"json": {"text": ["a"]}},
    {"json": [1, 2]},                               # wrong shape
    {"content": b"not json", "headers": {"content-type": "application/json"}},
    {"content": b"\xff\xfe", "headers": {"content-type": "application/json"}},
    {"content": b"", "headers": {"content-type": "application/json"}},
])
async def test_post_message_bad_body_is_4xx_and_stores_nothing(client, kw):
    r = await client.post("/messages", **kw)
    assert 400 <= r.status_code < 500
    assert db.list_messages(client.bus.conn) == []


async def test_post_message_empty_and_huge_text_never_500(client):
    for text in ("", "   ", "x" * 2_000_000):
        r = await client.post("/messages", json={"text": text})
        assert r.status_code < 500
        if r.status_code == 200:  # accepted means durable, so it must reach a terminal state later
            assert db.get_message(client.bus.conn, db.list_messages(client.bus.conn)[-1]["id"])


async def test_replay_unknown_and_non_dead_is_404(client):
    assert (await client.post("/dead/nope/replay")).status_code == 404
    mid = await client.bus.publish("t.x", {})
    assert (await client.post(f"/dead/{mid}/replay")).status_code == 404
    assert (await client.get("/results/unknown")).json()["done"] is False


# ---------- bus (both backends) ----------


async def test_ack_nack_unknown_id_do_not_raise(make_bus):
    bus = make_bus()
    try:
        await bus.ack("nope")
        await bus.nack("nope", "x")
    except Exception as e:  # sqlite nack reads the row; unknown id must not crash the caller silently
        pytest.fail(f"unknown id raised {e!r}")


async def test_poison_message_does_not_block_later_ones(make_bus, topic):
    bus = make_bus()
    got = []

    async def handler(msg):
        if msg.payload.get("poison"):
            raise RuntimeError("always")
        got.append(msg.payload["n"])
        await bus.ack(msg.id)

    bus.subscribe(topic, handler, "g")
    await bus.start()
    await bus.publish(topic, {"poison": True})
    for n in range(3):
        await bus.publish(topic, {"n": n})
    await until(lambda: len(got) == 3, 5)
    assert sorted(got) == [0, 1, 2]


async def test_handler_exception_goes_dead_after_max_attempts(make_bus, db_path, topic):
    bus = make_bus()
    calls = []

    async def handler(msg):
        calls.append(msg.attempts)
        raise RuntimeError("always")

    bus.subscribe(topic, handler, "g")
    await bus.start()
    await bus.publish(topic, {})
    await until(lambda: len(calls) >= 3, 5)
    await asyncio.sleep(0.5)
    assert len(calls) == 3  # max_retries=3 in FAST, then dead and not delivered again


async def test_handler_hang_is_redelivered_after_visibility_timeout(make_bus, topic):
    bus = make_bus()
    seen = []

    async def handler(msg):
        seen.append(msg.attempts)
        if len(seen) == 1:
            await asyncio.sleep(30)  # "crashed": never acks
        await bus.ack(msg.id)

    bus.subscribe(topic, handler, "g")
    await bus.start()
    await bus.publish(topic, {})
    await until(lambda: len(seen) >= 2, 5)


async def test_replay_of_non_dead_message_does_not_redeliver(make_bus, topic):
    bus = make_bus()
    box = Box(bus)
    bus.subscribe(topic, box, "g")
    await bus.start()
    mid = await bus.publish(topic, {})
    await until(lambda: len(box.got) == 1)
    await asyncio.sleep(0.3)
    await bus.replay_dead(mid)
    await bus.replay_dead("nope")
    await asyncio.sleep(0.5)
    assert len(box.got) == 1


async def test_malformed_payload_row_is_not_fatal_to_the_bus(db_path, topic):
    bus = SqliteBus(db.connect(db_path), max_retries=3, backoff_base=0.05, visibility_timeout=0.3, poll=0.05)
    box = Box(bus)
    bus.subscribe(topic, box, "g")
    now = 1.0
    bus.conn.execute("INSERT INTO bus_messages (id, topic, payload, created_at, updated_at) VALUES ('bad',?,?,?,?)",
                     (topic, "{not json", now, now))
    bus.conn.commit()
    await bus.start()
    await bus.publish(topic, {"ok": 1})
    await until(lambda: len(box.got) == 1, 3)  # the good message still arrives
    await bus.close()
    # and the bad row is accounted for: not done, and not silently deleted
    assert db.get_message(db.connect(db_path), "bad")["state"] != "done"


# ---------- orchestrator ----------


@pytest.fixture
async def env(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    e = Env(db_path)
    await e.bus.start()
    yield e
    await e.bus.close()
    await e.stop_agents()


def work_state(env):
    return env.state("work.")


async def serve_raw(handler):
    """A plain TCP/HTTP server on a free port, standing in for a broken agent."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = await asyncio.start_server(handler, sock=sock)
    return server, sock.getsockname()[1]


async def test_router_exception_never_loses_the_message(env, monkeypatch):
    await env.start_agent("a1", ["grocery_price"])
    real, calls = router_mod.find_agent, []

    def flaky_find(conn, text):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("router crash")
        return real(conn, text)

    monkeypatch.setattr(router_mod, "find_agent", flaky_find)
    await env.request("m1", "price of milk")
    await wait_for(lambda: any(r["status"] == "done" for r in env.results()))
    assert env.state("request.")[0][0] == "done"


async def test_work_for_unknown_agent_id_ends_dead(env):
    await env.bus.publish("work.ghost", {"message_id": "g1", "task_id": "g1", "text": "hi"})
    await wait_for(lambda: work_state(env) and work_state(env)[0][0] == "dead")
    assert env.results()[-1]["status"] == "dead"


async def test_agent_returns_garbage_ends_dead(env):
    async def garbage(reader, writer):
        await reader.read(1024)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\nnot a2a!!")
        await writer.drain()
        writer.close()

    server, port = await serve_raw(garbage)
    db.put_agent(env.conn, "junk", {"name": "junk", "goal_prompt": "t", "skills": ["grocery_price"]}, port, "up")
    await env.request("m1", "price of milk")
    await wait_for(lambda: work_state(env) and work_state(env)[0][0] == "dead")
    assert env.results()[-1]["status"] == "dead"
    server.close()


async def test_agent_timeout_ends_dead(env):
    async def silent(reader, writer):
        await asyncio.sleep(30)

    server, port = await serve_raw(silent)
    db.put_agent(env.conn, "slow", {"name": "slow", "goal_prompt": "t", "skills": ["grocery_price"]}, port, "up")
    env.bus.subscribe  # Env's Delivery uses timeout=2; retries stay within the wait below
    await env.request("m1", "price of milk")
    await wait_for(lambda: work_state(env) and work_state(env)[0][0] == "dead", 20)
    server.close()


async def test_agent_card_unreachable_ends_dead(env):
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    port = free.getsockname()[1]
    free.close()
    db.put_agent(env.conn, "gone", {"name": "gone", "goal_prompt": "t", "skills": ["grocery_price"]}, port, "up")
    await env.request("m1", "price of milk")
    await wait_for(lambda: work_state(env) and work_state(env)[0][0] == "dead")


# ---------- factory ----------


@pytest.fixture
async def fenv(db_path):
    bus = SqliteBus(db.connect(db_path), poll=0.05, backoff_base=0.05)
    f = Factory(bus, db_path, health_interval=0.2, planner=stub())
    await bus.start()
    yield bus, f, db_path
    await f.close()
    await bus.close()


async def test_factory_invalid_specs_create_nothing(fenv):
    bus, f, _ = fenv
    assert await f.create_agent("") is None
    assert await f.create_agent("zzz nothing matches") is None
    assert await f.create_agent("anything", skills=[]) is None
    assert db.list_agents(bus.conn) == []


async def test_factory_unknown_skill_name_does_not_crash_or_serve_skills(fenv):
    bus, f, _ = fenv
    info = await f.create_agent("x", skills=["no_such_type"])
    assert info is None or info["skills"] == ["no_such_type"]  # either refuses, or serves an agent with no real skill


async def test_factory_skips_busy_ports_and_allows_duplicate_creates(fenv, monkeypatch):
    bus, f, _ = fenv
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    monkeypatch.setattr(config, "AGENT_BASE_PORT", blocker.getsockname()[1])
    a = await f.create_agent("grocery price")
    b = await f.create_agent("grocery price")
    assert a["agent_id"] != b["agent_id"]
    ports = {db.get_agent(bus.conn, x["agent_id"])["port"] for x in (a, b)}
    assert len(ports) == 2 and blocker.getsockname()[1] not in ports
    blocker.close()


async def test_factory_stop_unknown_agent_is_harmless(fenv):
    bus, f, _ = fenv
    await f.stop_agent("ghost")
    assert db.get_agent(bus.conn, "ghost") is None


async def test_factory_create_message_with_bad_payload_ends_terminal(fenv):
    bus, f, _ = fenv
    await f.start()
    mid = await bus.publish("factory.create", {"wrong": "shape"})
    await until(lambda: db.get_message(bus.conn, mid)["state"] in ("done", "dead"), 5)


# ---------- agents ----------


async def test_funds_bad_amounts_are_fatal_errors(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    for text in ("add abc to bob", "add funds", "remove 5 from nobody"):
        with pytest.raises(AgentError) as e:
            await funds_run(text)
        assert e.value.retryable is False


async def test_queue_drain_on_empty_queue_and_junk_input(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    assert (await queue_run("drain")).startswith("drained 0")
    with pytest.raises(AgentError):
        await queue_run("hold")
