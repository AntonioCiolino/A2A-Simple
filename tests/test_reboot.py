"""Phase 6: run the real app, kill -9 it mid-flight, restart on the same DB, check nothing was lost.
Runs once per bus backend (redis is skipped when no Redis answers)."""
import json
import os
import signal
import socket
import subprocess
import sys
import time

import httpx
import pytest

from src import config
from src.store import db
from tests.conftest import _redis_up

MESSAGES = {
    "milk": "price of milk",              # needs a new grocery agent
    "call": "route a call to bob",        # needs a second new agent; no destination: it asks (A2A input_required)
    "add1": "add 10 to alice", "add2": "add 10 to alice", "add3": "add 10 to alice",
    "boom": "throw an error",             # fatal skill error: must end dead
    "flaky": "flaky failure please",      # retries, then done
}


WATCHED = ("request.new", "factory.create")  # topics this test checks are drained (result.* is consumed by the UI, not started here)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def terminal(conn) -> dict[str, str]:
    """message_id -> final status, read from the result.<id> events (same for both buses)."""
    out = {}
    for e in db.list_events(conn, 0, 100000):
        body = json.loads(e["body"] or "{}")
        topic = body.get("topic", "")
        if e["kind"] == "publish" and topic.startswith("result.") and body["payload"]["status"] in ("done", "dead", "rejected", "input_required"):
            out[topic[len("result."):]] = body["payload"]["status"]
    return out


@pytest.fixture(params=["sqlite", "redis"])
def backend(request):
    if request.param == "redis" and not _redis_up():
        pytest.skip("redis_bus missing or no Redis answering on REDIS_URL")
    return request.param


def test_kill_9_mid_flight_then_restart(backend, tmp_path):
    db_path = str(tmp_path / "reboot.db")
    ui, base = free_port(), free_port()
    redis_url = config.REDIS_URL.rstrip("/").split("/", 3)[:3]
    redis_url = "/".join(redis_url) + "/15"  # isolated Redis db for this test
    env = {**os.environ, "A2A_DB": db_path, "BUS_BACKEND": backend, "UI_PORT": str(ui), "AGENT_BASE_PORT": str(base),
           "REDIS_URL": redis_url, "BACKOFF_BASE": "0.5", "VISIBILITY_TIMEOUT": "3", "MAX_RETRIES": "3"}
    if backend == "redis":
        import redis
        redis.Redis.from_url(redis_url).flushdb()
    url = f"http://127.0.0.1:{ui}"
    procs = []

    def boot():
        p = subprocess.Popen([sys.executable, "-m", "src.main"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(p)
        for _ in range(300):
            try:
                httpx.get(url + "/agents", timeout=1)
                return p
            except httpx.HTTPError:
                time.sleep(0.1)
        raise AssertionError("app did not start")

    def wait(cond, secs, what):
        end = time.time() + secs
        while time.time() < end:
            if cond():
                return
            time.sleep(0.05)
        raise AssertionError("timed out: " + what)

    try:
        p1 = boot()
        conn = db.connect(db_path)
        ids = {httpx.post(url + "/messages", json={"text": t}).json()["message_id"]: name for name, t in MESSAGES.items()}
        # kill as soon as one result exists but others are still in flight
        wait(lambda: terminal(conn), 30, "first result")
        p1.send_signal(signal.SIGKILL)
        p1.wait()
        before = terminal(conn)
        assert len(before) < len(ids), "everything finished before the kill; test did not exercise mid-flight"
        agents_before = {a["id"]: a["port"] for a in db.list_agents(conn)}
        assert agents_before, f"no agents existed at kill time; terminal={before}, events={[(e['kind'], e['body'][:90]) for e in db.list_events(conn, 0, 100)]}"

        boot()
        wait(lambda: set(ids) <= set(terminal(conn)), 60, f"all messages terminal, have {terminal(conn)}")
        final = terminal(conn)
        assert set(final) >= set(ids), "a message went missing"
        assert final[next(i for i, n in ids.items() if n == "boom")] == "dead"
        assert final[next(i for i, n in ids.items() if n == "call")] == "input_required"
        assert all(final[i] in ("done", "dead", "input_required") for i in ids)

        # agents restored: same ids still up and answering their card
        agents = {a["id"]: a for a in db.list_agents(conn)}
        for aid in agents_before:
            assert agents[aid]["status"] == "up"
            assert httpx.get(f"http://127.0.0.1:{agents[aid]['port']}/.well-known/agent-card.json").status_code == 200

        # effects applied once: three "add 10" messages, alice has exactly 30 despite redelivery
        bal = conn.execute("SELECT balance FROM funds WHERE account='alice'").fetchone()
        assert bal and bal["balance"] == 30.0
        # one result row per message in the agent store
        rows = [r["message_id"] for r in conn.execute("SELECT message_id FROM results")]
        assert len(rows) == len(set(rows))

        # quiescence: nothing left pending or in flight
        time.sleep(1.5)
        if backend == "sqlite":
            assert not [m["topic"] for m in db.list_messages(conn) if m["state"] in ("pending", "in_flight") and m["topic"] in WATCHED
                        or m["state"] in ("pending", "in_flight") and m["topic"].startswith("work.")]
        else:
            import redis
            r = redis.Redis.from_url(redis_url, decode_responses=True)
            assert r.zcard("bus:delayed") == 0
            for s in r.scan_iter(match="*", _type="stream"):
                if s in WATCHED or s.startswith("work."):
                    assert r.xlen(s) == 0, f"{s} not drained"
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
                p.wait()
