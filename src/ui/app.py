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
from src.agents import launchable_agent_types
from src.store import db
from src.ui import external, registry, topology

INDEX = Path(__file__).with_name("static") / "index.html"


class Text(BaseModel):
    text: str
    reply_to: str | None = None  # answer to an agent's question (input_required): continues that A2A task


class Goal(BaseModel):
    goal_prompt: str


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
        known = {t.NAME: t.DESCRIPTION for t in launchable_agent_types()}
        out = []
        for a in db.list_agents(conn):
            spec = json.loads(a["spec_json"])
            kind = (spec.get("skills") or [None])[0]
            out.append({"id": a["id"], "spec": spec, "port": a["port"], "status": a["status"], "kind": a["kind"],
                        "url": a["url"], "queued": await bus.queued(topics.work(a["id"])),
                        "type": kind, "description": known.get(kind) or spec.get("goal_prompt", "")})
        return out

    @app.post("/agents")
    async def create_agent(body: Goal):
        request_id = uuid.uuid4().hex
        await bus.publish(topics.FACTORY_CREATE, {"goal_prompt": body.goal_prompt, "request_id": request_id})
        return {"request_id": request_id}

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
