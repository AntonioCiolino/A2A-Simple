import json
import shutil
import subprocess
import httpx
import pytest
from src import config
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
async def test_empty_has_only_core(client, monkeypatch):
    monkeypatch.setattr(config, "PLANNER", "stub")  # the stub planner draws no planner node
    nodes, links = await topo(client)
    assert set(nodes) == {"ui", "bus", "orchestrator", "factory"} and links == {("ui", "bus"), ("bus", "orchestrator"), ("bus", "factory")}
    assert all(set(n) == {"id", "type", "kind", "status", "queued", "name", "description", "home"} for n in nodes.values())
    assert all(n["description"] for n in nodes.values())  # every node explains itself on hover
async def test_after_create_stop_kill(client):
    conn = client.bus.conn
    db.put_agent(conn, "a1", {"name": "a1"}, 9100, "up")
    nodes, links = await topo(client)
    assert nodes["a1"] == {"id": "a1", "type": "agent", "kind": "managed", "status": "up", "queued": 0, "name": "a1", "description": "", "home": "add-on"}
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
    for name, media in [("graph.js", "text/javascript"), ("icon.svg", "image/svg+xml"), ("icon-180.png", "image/png")]:
        r = await client.get("/static/" + name)
        assert r.status_code == 200 and r.headers["content-type"].startswith(media), name
    page = (await client.get("/")).text
    assert '<link rel="icon" href="/static/icon.svg"' in page and 'href="/static/icon-180.png"' in page
    assert '<div class="brand"><img src="/static/icon.svg"' in page  # the sidebar header shows the icon too
    assert "System graph" in (await client.get("/")).text
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_event_to_edge_mapping():
    cases = [
        ("publish", {"topic": "request.new", "payload": {}}, ["ui", "bus"]),
        ("publish", {"topic": "work.a1", "payload": {}}, ["bus", "a1"]),
        ("publish", {"topic": "result.t1", "payload": {}}, ["bus", "ui"]),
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
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_path_goes_through_the_orchestrator():
    cases = [{"topic": "request.new"}, {"topic": "work.a1"}, {"topic": "factory.create"}, {"topic": "result.t1"}, {"topic": "x"}]
    script = ("const {pathFor}=require('./src/ui/static/graph.js');"
              "console.log(JSON.stringify(JSON.parse(process.argv[1]).map(b=>pathFor('publish',b))));")
    out = subprocess.run(["node", "-e", script, json.dumps(cases)], capture_output=True, text=True, check=True,
                         cwd=str(__import__("pathlib").Path(__file__).parent.parent)).stdout
    assert json.loads(out) == [[["ui", "bus"], ["bus", "orchestrator"]], [["orchestrator", "bus"], ["bus", "a1"]],
                               [["orchestrator", "bus"], ["bus", "factory"]], [["orchestrator", "bus"], ["bus", "ui"]], None]
@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_page_scripts_parse(tmp_path):
    """A syntax error in index.html's inline script silently kills the whole UI (agents, events, dead letters)."""
    root = __import__("pathlib").Path(__file__).parent.parent / "src/ui/static"
    page = tmp_path / "page.js"
    page.write_text((root / "index.html").read_text().rsplit("<script>", 1)[1].split("</script>")[0])
    for f in (page, root / "graph.js"):
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

@pytest.mark.parametrize("planner,expect", [("laya", {"laya"}), ("openai", {"openai"}), ("cascade", {"laya", "openai"}), ("stub", set())])
async def test_planner_nodes_hang_off_the_orchestrator(client, monkeypatch, planner, expect):
    monkeypatch.setattr(config, "PLANNER", planner)
    nodes, links = await topo(client)
    assert {i for i, n in nodes.items() if n["type"] == "planner"} == expect
    assert all(("orchestrator", p) in links and ("bus", p) not in links for p in expect)


@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_plan_hops():
    cases = [{"planner": "cascade", "laya": {"choice": "funds", "confidence": 0.9}, "decided_by": "laya"},
             {"planner": "cascade", "laya": {"choice": "none", "confidence": 0.44}, "decided_by": "openai", "backup": {"choice": "route_call"}},
             {"planner": "openai", "choice": "funds"}, {"variant": "C", "choice": "none", "confidence": 0.67}, {}]
    script = ("const {planHops}=require('./src/ui/static/graph.js');"
              "console.log(JSON.stringify(JSON.parse(process.argv[1]).map(planHops)));")
    out = subprocess.run(["node", "-e", script, json.dumps(cases)], capture_output=True, text=True, check=True,
                         cwd=str(__import__("pathlib").Path(__file__).parent.parent)).stdout
    assert json.loads(out) == [[["orchestrator", "laya", "laya: funds 90%"]],
                               [["orchestrator", "laya", "laya: none 44%"], ["orchestrator", "openai", "openai: route_call"]],
                               [["orchestrator", "openai", "openai: funds"]], [["orchestrator", "laya", "laya: none 67%"]], []]


async def test_agent_nodes_carry_type_name_and_description(client):
    from src.agents.internal.grocery_price import DESCRIPTION
    db.put_agent(client.bus.conn, "grocery_price-1", {"name": "grocery_price-1", "goal_prompt": "price of milk", "skills": ["grocery_price"]}, 9100, "up")
    db.put_agent(client.bus.conn, "ext-x", {"name": "x", "goal_prompt": "an add-on from its card", "skills": ["x"]}, 9300, "up", "external", "http://127.0.0.1:9300")
    nodes, _ = await topo(client)
    assert (nodes["grocery_price-1"]["name"], nodes["grocery_price-1"]["description"]) == ("grocery_price", DESCRIPTION)
    assert (nodes["ext-x"]["name"], nodes["ext-x"]["description"]) == ("x", "an add-on from its card")  # unknown type: card text
def test_a2a_hop_draws_agent_to_agent_calls_only():
    """a2a events between two agents become one dot straight between them (no bus); calls from the orchestrator do not."""
    nodes = [{"id": "ext-d20-1", "type": "agent", "name": "d20", "status": "up"},
             {"id": "email_router-1", "type": "agent", "name": "email_router", "status": "up"},
             {"id": "notifier-1", "type": "agent", "name": "notifier", "status": "down"}]
    cases = [{"caller": "d20", "agent": "email_router", "phase": "start", "text": "email to sales {}"},
             {"caller": "d20", "agent": "email_router", "phase": "finish", "state": "completed", "text": "email routed to sales"},
             {"caller": "d20", "agent": "email_router", "phase": "finish", "state": "failed", "text": "boom"},
             {"caller": "orchestrator", "agent": "d20", "phase": "start", "text": "roll"},
             {"caller": "email_router", "agent": "notifier", "phase": "start", "text": "x"},  # notifier is down: no dot
             {"agent": "d20", "phase": "start"}]
    script = ("const {a2aHop}=require('./src/ui/static/graph.js');const [c,n]=JSON.parse(process.argv[1]);"
              "console.log(JSON.stringify(c.map(b => a2aHop(b, n))));")
    out = subprocess.run(["node", "-e", script, json.dumps([cases, nodes])], capture_output=True, text=True, check=True,
                         cwd=str(__import__("pathlib").Path(__file__).parent.parent)).stdout
    assert json.loads(out) == [
        {"from": "ext-d20-1", "to": "email_router-1", "label": "A2A email_router: email to sales {}", "color": "#36c9c6"},
        {"from": "email_router-1", "to": "ext-d20-1", "label": "A2A completed: email routed to sales", "color": "#4fd18b"},
        {"from": "email_router-1", "to": "ext-d20-1", "label": "A2A failed: boom", "color": "#d00"},
        None, None, None]
