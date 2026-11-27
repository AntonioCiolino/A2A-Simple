import json
import shutil
import subprocess
import httpx
import pytest
from src.bus.sqlite_bus import SqliteBus
from src.store import db
from src.ui.app import create_app
from src.ui.topology import build
@pytest.fixture
async def client(db_path):
    bus = SqliteBus(db.connect(db_path))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(bus)), base_url="http://t") as c:
        c.bus = bus
        yield c
    await bus.close()
async def topo(c):
    t = (await c.get("/topology")).json()
    return {n["id"]: n for n in t["nodes"]}, {(l["source"], l["target"]) for l in t["links"]}
async def test_empty_has_only_core(client):
    nodes, links = await topo(client)
    assert set(nodes) == {"ui", "bus", "orchestrator", "factory"} and links == {("ui", "bus"), ("bus", "orchestrator"), ("bus", "factory")}
    assert all(set(n) == {"id", "type", "kind", "status", "queued"} for n in nodes.values())
async def test_after_create_stop_kill(client):
    conn = client.bus.conn
    db.put_agent(conn, "a1", {"name": "a1"}, 9100, "up")
    nodes, links = await topo(client)
    assert nodes["a1"] == {"id": "a1", "type": "agent", "kind": "managed", "status": "up", "queued": 0}
    assert ("bus", "a1") in links and ("factory", "a1") in links
    db.set_agent_status(conn, "a1", "down")  # killed / stopped: still drawn, grey
    assert (await topo(client))[0]["a1"]["status"] == "down"
    db.delete_agent(conn, "a1")  # removed: vanishes with its links
    nodes, links = await topo(client)
    assert "a1" not in nodes and not any("a1" in l for l in links)
async def test_external_down_with_queue_depth(client):
    db.put_agent(client.bus.conn, "x1", {"name": "x1"}, None, "down", "external", "http://127.0.0.1:9300")
    for i in range(3):
        await client.bus.publish("work.x1", {"message_id": str(i), "task_id": str(i), "text": "t"})
    nodes, links = await topo(client)
    assert (nodes["x1"]["kind"], nodes["x1"]["status"], nodes["x1"]["queued"]) == ("external", "down", 3)
    assert ("bus", "x1") in links and ("factory", "x1") not in links  # factory never manages it
def test_build_pure():
    assert len(build([])["nodes"]) == 4
async def test_assets_served_and_whitelisted(client):
    assert (await client.get("/static/graph.js")).status_code == 200
    assert (await client.get("/static/d3.v7.min.js")).status_code == 200
    assert (await client.get("/static/..%2Fapp.py")).status_code == 404
    assert (await client.get("/static/nope.js")).status_code == 404
    assert "System graph" in (await client.get("/")).text
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_event_to_edge_mapping():
    cases = [
        ("publish", {"topic": "request.new", "payload": {}}, ["ui", "bus"]),
        ("publish", {"topic": "work.a1", "payload": {}}, ["bus", "a1"]),
        ("publish", {"topic": "result.t1", "payload": {}}, ["bus", "orchestrator"]),
        ("publish", {"topic": "factory.create", "payload": {}}, ["bus", "factory"]),
        ("publish", {"topic": "agent.up", "payload": {"agent_id": "a1"}}, ["factory", "a1"]),
        ("publish", {"topic": "agent.down", "payload": {"agent_id": "a1"}}, ["factory", "a1"]),
        # ignored: unknown topic/kind, free-form events, missing ids, garbage
        ("publish", {"topic": "event.orchestrator.step", "payload": {}}, None),
        ("publish", {"topic": "mystery", "payload": {}}, None),
        ("publish", {"topic": "work.", "payload": {}}, None),
        ("publish", {"topic": "agent.up", "payload": {}}, None),
        ("publish", {}, None),
        ("publish", "not json{", None),
        ("publish", None, None),
        ("dead", {"error": "x"}, None),
        ("park", {"topic": "work.a1"}, None),
        ("nonsense", {"topic": "work.a1"}, None),
    ]
    script = ("const {edgeFor}=require('./src/ui/static/graph.js');const c=JSON.parse(process.argv[1]);"
              "console.log(JSON.stringify(c.map(([k,b])=>edgeFor(k,b))));")
    out = subprocess.run(["node", "-e", script, json.dumps(cases)], capture_output=True, text=True, check=True,
                         cwd=str(__import__("pathlib").Path(__file__).parent.parent)).stdout
    assert json.loads(out) == [e for _, _, e in cases]
    # body arriving as a JSON string (as the SSE feed delivers it) is parsed
    s = "console.log(JSON.stringify(require('./src/ui/static/graph.js').edgeFor('publish','{\"topic\":\"work.a2\"}')))"
    assert json.loads(subprocess.run(["node", "-e", s], capture_output=True, text=True, check=True,
                                     cwd=str(__import__("pathlib").Path(__file__).parent.parent)).stdout) == ["bus", "a2"]

async def test_sse_forwards_orchestrator_step_events(client):
    await client.bus.publish("event.orchestrator.step", {"node": "plan", "phase": "start", "message_id": "m1"})
    text = (await client.get("/events?once=true")).text
    data = [json.loads(l[6:]) for l in text.splitlines() if l.startswith("data: ")]
    assert any(json.loads(d["body"])["topic"] == "event.orchestrator.step" and json.loads(d["body"])["payload"]["node"] == "plan" for d in data)
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_event_to_step_highlight_mapping():
    step = lambda n, ph: ("publish", {"topic": "event.orchestrator.step", "payload": {"node": n, "phase": ph}})
    cases = [step("plan", "start"), step("plan", "finish"), ("publish", {"topic": "event.orchestrator.step", "payload": {"phase": "start"}}),
             step("plan", "weird"), ("publish", {"topic": "work.a1", "payload": {"node": "plan", "phase": "start"}}),
             ("dead", {"topic": "event.orchestrator.step"}), ("publish", "garbage{"), ("publish", None)]
    script = ("const {stepFor}=require('./src/ui/static/graph.js');const c=JSON.parse(process.argv[1]);"
              "console.log(JSON.stringify(c.map(([k,b])=>stepFor(k,b))));")
    out = subprocess.run(["node", "-e", script, json.dumps(cases)], capture_output=True, text=True, check=True,
                         cwd=str(__import__("pathlib").Path(__file__).parent.parent)).stdout
    assert json.loads(out) == [{"id": "step:plan", "on": True}, {"id": "step:plan", "on": False}, None, None, None, None, None, None]
