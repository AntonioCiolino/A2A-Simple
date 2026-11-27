"""UI launch/stop of external agents as detached processes. Real subprocesses, both bus backends where the bus is involved."""
import asyncio
import json
import os
import signal
import socket
import types
import uuid
import httpx
import pytest
from src import config
from src.bus import topics
from src.orchestrator.delivery import Delivery
from src.store import db
from src.ui import external
from src.ui.app import create_app
from tests.test_bus import until
from tests.test_external import Proc, free_port
@pytest.fixture
async def L(make_bus, db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setattr(config, "EXTERNAL_PARK_RETRY", 0.2)
    bus = make_bus(max_retries=2, visibility_timeout=5)
    conn = db.connect(db_path)
    Delivery(bus, conn, timeout=2).start()
    await bus.start()
    l = types.SimpleNamespace(bus=bus, conn=conn, db_path=db_path, make_bus=make_bus, procs=[], mine=[])
    l.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(bus, conn)), base_url="http://t", timeout=30)
    async def launch(type="funds", port=None):
        l.port = free_port() if port is None else port
        return await l.http.post("/agents/external/launch", json={"type": type, "port": l.port})
    def pid(port):
        return int((external.runtime() / f"{port}.pid").read_text())
    def rows():
        return [a for a in db.list_agents(conn) if a["kind"] == "external"]
    async def send(agent_id, text):
        mid = uuid.uuid4().hex
        l.mine.append(await l.bus.publish(topics.work(agent_id), {"message_id": mid, "task_id": mid, "text": text}))
        return mid
    l.launch, l.pid, l.rows, l.send = launch, pid, rows, send
    l.alive = lambda port: external.ours(pid(port))
    l.result = lambda mid: json.loads(db.get_result(conn, "delivery:" + mid) or "null")
    l.dead = lambda: [x for x in db.list_events(conn) if x["kind"] == "dead" and x["ref_id"] in l.mine]
    l.balance = lambda: (conn.execute("SELECT balance FROM funds WHERE account='alice'").fetchone() or [0])[0]
    yield l
    for f in external.runtime().glob("*.pid"):  # no stray processes, whatever the test did
        try:
            os.killpg(int(f.read_text()), signal.SIGKILL)
            os.waitpid(int(f.read_text()), 0)
        except (ProcessLookupError, ChildProcessError, ValueError):
            pass
    for p in l.procs:
        p.kill()
    await l.http.aclose()
    conn.close()
async def test_launch_then_stop_kills_the_process(L):
    r = await L.launch()
    assert r.status_code == 200 and r.json()["kind"] == "external" and r.json()["status"] == "up"
    pid, aid = L.pid(L.port), r.json()["agent_id"]
    assert os.getpgid(pid) == pid and os.getpgid(pid) != os.getpgid(os.getpid())  # own process group, detached
    assert (external.runtime() / f"funds-{L.port}.log").exists()
    assert [a["id"] for a in (await L.http.get("/agents")).json()] == [aid]
    s = await L.http.post(f"/agents/external/{aid}/stop")
    assert s.status_code == 200 and s.json()["status"] == "down"
    assert not external.ours(pid) and not (external.runtime() / f"{L.port}.pid").exists()
    assert db.get_agent(L.conn, aid)["status"] == "down"
    assert (await L.http.get("/agents")).json()[0]["status"] == "down"
async def test_busy_port_rejected(L):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        r = await L.launch(port=s.getsockname()[1])
    assert r.status_code == 409 and L.rows() == [] and not list(external.runtime().glob("*.pid"))
async def test_unknown_type_and_bad_ports_rejected(L):
    assert (await L.launch("nope")).status_code == 400
    for port in (0, 80, 1023, 65536, 70000, -5):
        assert (await L.launch(port=port)).status_code == 400, port
    for port in ("abc", 9300.5, None, "", [1]):
        r = await L.http.post("/agents/external/launch", json={"type": "funds", "port": port})
        assert r.status_code == 422, port
    assert (await L.http.post("/agents/external/launch", json={"port": 9300})).status_code == 422
    assert L.rows() == [] and not list(external.runtime().glob("*.pid"))
async def test_stop_unknown_id_is_404(L):
    assert (await L.http.post("/agents/external/nope/stop")).status_code == 404
async def test_stop_of_cli_launched_agent_is_refused_and_leaves_it_running(L):
    p = Proc(L.db_path)
    L.procs.append(p)
    await p.start()
    aid = (await L.http.post("/agents/external", json={"url": p.url})).json()["agent_id"]
    r = await L.http.post(f"/agents/external/{aid}/stop")
    assert r.status_code == 409 and "not launched by the core" in r.json()["detail"]
    assert p.p.poll() is None
    httpx.get(p.url + "/.well-known/agent-card.json").raise_for_status()
async def test_stale_pidfile_does_not_kill_an_unrelated_process(L):
    p = Proc(L.db_path)  # CLI agent on the port, plus a pidfile pointing at an unrelated process (this test runner)
    L.procs.append(p)
    await p.start()
    aid = (await L.http.post("/agents/external", json={"url": p.url})).json()["agent_id"]
    (external.runtime() / f"{p.port}.pid").write_text(str(os.getpid()))
    assert (await L.http.post(f"/agents/external/{aid}/stop")).status_code == 409
    assert p.p.poll() is None
async def test_launch_twice_on_same_port(L):
    first = await L.launch()
    pid = L.pid(L.port)
    second = await L.launch(port=L.port)
    assert first.status_code == 200 and second.status_code == 409
    assert len(L.rows()) == 1 and L.pid(L.port) == pid and external.ours(pid)  # first one untouched
async def test_launched_agent_survives_core_restart_and_stays_registered(L):
    r = await L.launch()
    aid, pid = r.json()["agent_id"], L.pid(L.port)
    await L.bus.close()  # core goes away
    L.bus = L.make_bus(max_retries=2, visibility_timeout=5)
    Delivery(L.bus, L.conn, timeout=2).start()
    await L.bus.start()
    assert external.ours(pid)
    httpx.get(f"http://127.0.0.1:{L.port}/.well-known/agent-card.json").raise_for_status()
    assert [x["id"] for x in L.rows()] == [aid]
    mid = await L.send(aid, "add 10 to alice")  # the new core still delivers to it
    await until(lambda: L.result(mid), 10)
    assert L.balance() == 10 and not L.dead()
    assert (await L.http.post(f"/agents/external/{aid}/stop")).status_code == 200  # a new core can still stop it (pidfile)
async def test_messages_queue_while_stopped_and_drain_after_relaunch(L):
    r = await L.launch()
    aid, port = r.json()["agent_id"], L.port
    assert (await L.http.post(f"/agents/external/{aid}/stop")).status_code == 200
    sent = [await L.send(aid, "add 10 to alice") for _ in range(4)]
    await asyncio.sleep(1.2)
    assert await L.bus.queued(topics.work(aid)) == 4 and not L.dead()
    assert (await L.http.get("/agents")).json()[0]["queued"] == 4
    again = await L.launch(port=port)  # same port: same URL, same row
    assert again.status_code == 200 and again.json()["agent_id"] == aid and len(L.rows()) == 1
    await until(lambda: all(L.result(m) for m in sent), 10)
    assert L.balance() == 40 and not L.dead()  # applied once each, none lost, none dead
    for _ in range(100):
        if await L.bus.queued(topics.work(aid)) == 0:
            break
        await asyncio.sleep(0.05)
    assert await L.bus.queued(topics.work(aid)) == 0
async def test_stop_when_already_stopped_is_a_noop(L):
    aid = (await L.launch()).json()["agent_id"]
    first = await L.http.post(f"/agents/external/{aid}/stop")
    second = await L.http.post(f"/agents/external/{aid}/stop")  # nothing on the port any more
    assert first.status_code == 200 and second.status_code == 200 and second.json()["note"] == "already stopped"
    assert L.rows()[0]["status"] == "down"
async def test_delete_launched_agent_stops_it_and_forgets_it(L):
    aid = (await L.launch()).json()["agent_id"]
    pid = L.pid(L.port)
    r = await L.http.delete(f"/agents/external/{aid}")
    assert r.status_code == 200 and r.json()["note"] == "stopped and deleted"
    assert L.rows() == [] and not external.ours(pid) and not list(external.runtime().glob("*.pid"))
    assert (await L.http.delete(f"/agents/external/{aid}")).status_code == 404
async def test_delete_cli_agent_deregisters_and_leaves_it_running(L):
    p = Proc(L.db_path)
    L.procs.append(p)
    await p.start()
    aid = (await L.http.post("/agents/external", json={"url": p.url})).json()["agent_id"]
    r = await L.http.delete(f"/agents/external/{aid}")
    assert r.status_code == 200 and "still running" in r.json()["note"] and L.rows() == []
    assert p.p.poll() is None
async def test_delete_turns_queued_messages_into_dead_letters(L):
    aid = (await L.launch()).json()["agent_id"]
    await L.http.post(f"/agents/external/{aid}/stop")
    await L.send(aid, "add 5 to alice")  # parked: the agent is down
    await asyncio.sleep(0.3)
    assert (await L.http.delete(f"/agents/external/{aid}")).status_code == 200
    await until(lambda: L.dead(), timeout=15)  # released by the park timer, no agent row: unknown agent -> dead
async def test_delete_unknown_or_managed_is_404(L):
    assert (await L.http.delete("/agents/external/nope")).status_code == 404
    db.put_agent(L.conn, "m1", {"name": "m1"}, 9100, "up")
    assert (await L.http.delete("/agents/external/m1")).status_code == 404
