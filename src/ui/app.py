"""Thin HTTP/SSE API over the bus and the store. No business logic."""
import asyncio
import json
import uuid
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from src.bus import topics
from src.bus.bus import Bus
from src.a2a_layer.card import card_json
from src.agents import all_agent_types, home, launchable_agent_types
from src.store import db
from src.ui import external, registry, topology

LABEL = {"core": "core", "internal": "managed", "external": "add-on"}  # folder -> what the UI calls it
INDEX = Path(__file__).with_name("static") / "index.html"


class Text(BaseModel):
    text: str
    reply_to: str | None = None  # answer to an agent's question (input_required): continues that A2A task


class Goal(BaseModel):
    goal_prompt: str = ""
    type: str | None = None  # start this core agent type directly (the Start a core agent launcher) instead of planning from a goal


def consume_results(bus: Bus) -> None:
    """The UI is the consumer of result.*: the browser gets each result over SSE (its publish event), so the bus message
    is acked here and does not stay pending."""
    async def take(msg) -> None:
        await bus.ack(msg.id)
    bus.subscribe(topics.RESULT + "*", take, "ui")


def create_app(bus: Bus, conn=None) -> FastAPI:
    conn = conn or getattr(bus, "conn", None) or db.connect()
    app = FastAPI(title="A2A demo UI")
    app.include_router(topology.router)
    app.include_router(external.router)
    app.include_router(registry.router)

    @app.get("/")
    def index():
        return FileResponse(INDEX)

    @app.post("/messages")
    async def post_message(body: Text):
        message_id = uuid.uuid4().hex
        payload = {"message_id": message_id, "text": body.text, **({"reply_to": body.reply_to} if body.reply_to else {})}
        await bus.publish(topics.REQUEST_NEW, payload, key=message_id)
        return {"message_id": message_id}

    @app.get("/results/{message_id}")
    def get_result(message_id: str):
        body = db.get_result(conn, message_id)
        return {"message_id": message_id, "done": body is not None, "body": body}

    @app.get("/agents")
    async def agents():
        """Agent rows plus `type` (its agent type) and `description` (the type's DESCRIPTION, else the card or goal text)."""
        known = {t.NAME: t for t in launchable_agent_types()}
        out = []
        for a in db.list_agents(conn):
            spec = json.loads(a["spec_json"])
            kind = (spec.get("skills") or [None])[0]
            out.append({"id": a["id"], "spec": spec, "port": a["port"], "status": a["status"], "kind": a["kind"],
                        "url": a["url"], "queued": await bus.queued(topics.work(a["id"])),
                        "type": kind, "home": LABEL[home(known[kind])] if kind in known else "add-on",
                        "description": known[kind].DESCRIPTION if kind in known else spec.get("goal_prompt", "")})
        return out

    @app.post("/agents")
    async def create_agent(body: Goal):
        """Start a core or managed agent: by `type` (always starts one), or by `goal_prompt` (planned; reuses a live one)."""
        internal = {t.NAME: t for t in all_agent_types()}
        if body.type is not None and body.type not in internal:
            raise HTTPException(400, f"unknown core or managed agent type '{body.type}' (add-ons are launched with /agents/external/launch)")
        if body.type is None and not body.goal_prompt.strip():
            raise HTTPException(400, "give a type or a goal_prompt")
        request_id = uuid.uuid4().hex
        payload = {"goal_prompt": body.goal_prompt or internal[body.type].DESCRIPTION, "request_id": request_id}
        await bus.publish(topics.FACTORY_CREATE, payload | ({"skills": [body.type]} if body.type else {}))
        return {"request_id": request_id}

    @app.delete("/agents/{agent_id}")
    async def delete_agent(agent_id: str):
        """Delete an agent the factory runs (core or managed): it stops and removes it. Add-ons use DELETE /agents/external/{id}."""
        row = db.get_agent(conn, agent_id)
        if not row or row["kind"] == "external":
            raise HTTPException(404, "no such core or managed agent")
        request_id = uuid.uuid4().hex
        await bus.publish(topics.FACTORY_DELETE, {"agent_id": agent_id, "request_id": request_id})
        return {"agent_id": agent_id, "request_id": request_id, "note": "deleting"}

    @app.get("/catalog")
    async def catalog():
        """Every agent type the system has, running or not: core (started at boot), managed (started on demand) and
        add-ons (own process), each with its Agent Card (built from the code) and its instances, up or down."""
        rows = await agents()
        out = []
        order = {"core": 0, "internal": 1, "external": 2}
        for t in sorted(launchable_agent_types(), key=lambda t: (order[home(t)], t.NAME)):
            out.append({"name": t.NAME, "home": LABEL[home(t)],
                        "description": t.DESCRIPTION, "tags": list(getattr(t, "TAGS", [])), "examples": list(t.EXAMPLES),
                        "autostart": home(t) == "core",
                        "card": card_json(t),
                        "instances": [{k: r[k] for k in ("id", "kind", "status", "port", "url", "queued")}
                                      for r in rows if r["type"] == t.NAME]})
        return {"types": out}

    @app.get("/events")
    async def events(once: bool = False, since: int = 0, last_event_id: int | None = Header(None)):
        """SSE tail of the events table. Resume with Last-Event-ID (automatic in browsers) or ?since=."""
        async def stream():
            last = last_event_id if last_event_id is not None else since
            while True:
                for e in db.list_events(conn, last):
                    last = e["id"]
                    data = json.dumps({"id": e["id"], "ts": e["ts"], "kind": e["kind"], "ref_id": e["ref_id"],
                                       "body": e["body"]})
                    yield f"id: {last}\ndata: {data}\n\n"
                if once:
                    return
                yield ": keepalive\n\n"
                await asyncio.sleep(0.5)
        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/dead")
    def dead():
        return [{"id": m["id"], "topic": m["topic"], "payload": json.loads(m["payload"]),
                 "attempts": m["attempts"], "last_error": m["last_error"]} for m in db.list_messages(conn, "dead")]

    @app.get("/dead/{msg_id}/trace")
    def dead_trace(msg_id: str):
        """Everything recorded about one dead letter: the bus row plus its events in order (publish, steps, plan decision, dead, replay)."""
        m = db.get_message(conn, msg_id)
        if not m:
            raise HTTPException(404, "no such message")
        payload = json.loads(m["payload"])
        mid = payload.get("message_id") if isinstance(payload, dict) else None
        def body(text):
            try:
                return json.loads(text)
            except (TypeError, ValueError):
                return text
        return {"message": {"id": m["id"], "topic": m["topic"], "state": m["state"], "attempts": m["attempts"],
                            "last_error": m["last_error"], "payload": payload},
                "events": [{"id": e["id"], "ts": e["ts"], "kind": e["kind"], "ref_id": e["ref_id"], "body": body(e["body"])}
                           for e in db.events_for(conn, [msg_id, mid], mid)]}

    @app.delete("/dead/{msg_id}")
    async def delete_dead(msg_id: str):
        if not await bus.delete_dead(msg_id):
            raise HTTPException(404, "no such dead message")
        return {"deleted": msg_id}

    @app.post("/dead/{msg_id}/replay")
    async def replay(msg_id: str):
        m = db.get_message(conn, msg_id)
        if not m or m["state"] != "dead":
            raise HTTPException(404, "no such dead message")
        await bus.replay_dead(msg_id)
        return {"replayed": msg_id}

    return app
