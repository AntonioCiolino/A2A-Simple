"""Capture real A2A JSON-RPC exchanges (request + response) made by src.a2a_layer.client.send_task, and the bus rows
of one request through the core. Output: runtime/capture.json (used for docs/A2A-AND-THE-BUS.md).
Needs the core on :8000 and the d20 add-on on :9310: `PYTHONPATH=. uv run python scripts/capture_a2a.py`."""
import os
import asyncio, json, sqlite3, time, uuid
import httpx
from src.a2a_layer import client as a2a

wire = []
Real = httpx.AsyncClient
async def log_req(r):
    if r.method == "POST":
        wire.append({"request": {"method": r.method, "url": str(r.url), "body": json.loads(r.content)}})
async def log_resp(r):
    if r.request.method == "POST":
        await r.aread(); wire[-1]["response"] = {"status": r.status_code, "body": r.json()}
a2a.httpx.AsyncClient = lambda **kw: Real(event_hooks={"request": [log_req], "response": [log_resp]}, **kw)

async def main():
    out = {}
    # 1. core -> d20 (what delivery sends) and 2. d20 -> email_router (what d20 sends after rolling): same send_task call
    await a2a.send_task("http://127.0.0.1:9310", "demo-" + uuid.uuid4().hex[:8], "roll a d20")
    roll = wire[-1]["response"]["body"]["result"]["task"]["artifacts"][0]["parts"][0]["text"]
    mail = [c for c in httpx.get("http://127.0.0.1:8000/registry", params={"tag": "email"}).json()["agents"]][0]
    url = mail["supportedInterfaces"][0]["url"]
    await a2a.send_task(url, uuid.uuid4().hex, 'email to billing ' + json.dumps({"from": "d20", "body": roll}))
    out["wire"] = wire
    # 3. one request through the core: the bus rows it produced
    mid = httpx.post("http://127.0.0.1:8000/messages", json={"text": "roll 2d6+3 and email it to billing"}).json()["message_id"]
    time.sleep(12)
    db = sqlite3.connect("a2a.db"); db.row_factory = sqlite3.Row
    rows = db.execute("select id, topic, key, payload, state, attempts, last_error from bus_messages where payload like ? order by created_at", (f"%{mid}%",)).fetchall()
    out["bus"] = [dict(r) | {"payload": json.loads(r["payload"])} for r in rows]
    out["plan"] = [json.loads(r[0]) for r in db.execute("select body from events where kind='plan' and ref_id=?", (mid,))]
    os.makedirs("runtime", exist_ok=True)
    json.dump(out, open("runtime/capture.json", "w"), indent=2)
    print(json.dumps(out, indent=2)[:6000])
asyncio.run(main())
