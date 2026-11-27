"""Task factory: runs each agent as a uvicorn A2A server inside this asyncio loop, one port each."""
import asyncio
import json
import socket
import uuid
import httpx
import uvicorn
from src import config
from src.a2a_layer.server import build_app
from src.bus import topics
from src.bus.bus import Bus, Message
from src.agents import all_agent_types
from src.store import db
from src.orchestrator.planner import catalog, make_planner
from .spec import AgentSpec
HOST = "127.0.0.1"
class Factory:
    def __init__(self, bus: Bus, db_path: str | None = None, health_interval: float = 5.0, planner=None, autostart: bool | None = None):
        self.bus, self.db_path, self.health_interval = bus, db_path, health_interval
        self.autostart = config.AUTOSTART if autostart is None else autostart
        self.planner = planner or make_planner()
        self.conn = db.connect(db_path)
        self.live: dict[str, tuple[uvicorn.Server, asyncio.Task]] = {}
        self._health: asyncio.Task | None = None
    async def start(self) -> None:
        """Boot: bring back every stored agent, start the core agent types, listen for factory.create, start the health loop."""
        await self.restore_all()
        if self.autostart:
            await self.start_core()
        self.bus.subscribe(topics.FACTORY_CREATE, self._on_create, "factory")
        self.bus.subscribe(topics.FACTORY_DELETE, self._on_delete, "factory")
        self._health = asyncio.create_task(self._health_loop())
    async def close(self) -> None:
        if self._health:
            self._health.cancel()
        for agent_id in list(self.live):
            await self._shutdown(agent_id)
    # --- public API ---
    async def plan_type(self, goal_prompt: str) -> list[str]:
        """Which agent type fits a goal: same input as the router (descriptions and examples from the Agent Cards),
        limited to the types this factory can start."""
        types, examples = await catalog(self.conn)
        mine = {t.NAME for t in all_agent_types()}
        return await self.planner.plan(goal_prompt, {k: v for k, v in types.items() if k in mine}, {k: v for k, v in examples.items() if k in mine})
    def live_agent_of(self, agent_type: str) -> str | None:
        """Id of an agent that is up and serves `agent_type` (managed or external), or None."""
        for row in db.list_agents(self.conn):
            if row["status"] == "up" and agent_type in json.loads(row["spec_json"]).get("skills", []):
                return row["id"]
        return None
    async def create_agent(self, goal_prompt: str, skills: list[str] | None = None, name: str | None = None) -> dict | None:
        skills = await self.plan_type(goal_prompt) if skills is None else skills
        if not skills:
            return None
        agent_id = f"{skills[0]}-{uuid.uuid4().hex[:6]}"
        spec = AgentSpec(name or agent_id, goal_prompt, skills)
        db.put_agent(self.conn, agent_id, spec.to_dict(), None, "down")
        return await self._spawn(agent_id)
    async def stop_agent(self, agent_id: str, reason: str = "stopped") -> None:
        await self._shutdown(agent_id)
        db.set_agent_status(self.conn, agent_id, "down")
        await self.bus.publish(topics.AGENT_DOWN, {"agent_id": agent_id, "reason": reason})
    async def delete_agent(self, agent_id: str) -> bool:
        """Stop a managed agent and remove its row. Work still queued for it dead-letters ("unknown agent") after the
        normal retries. A core type with AUTOSTART comes back at the next boot. False when there is no such managed agent."""
        if not db.get_agent(self.conn, agent_id) or self._external(agent_id):
            return False
        db.set_agent_status(self.conn, agent_id, "down")  # first: the health loop must not respawn it while it stops
        await self._shutdown(agent_id)
        db.delete_agent(self.conn, agent_id)
        db.add_event(self.conn, "agent_deleted", agent_id, {"agent_id": agent_id, "kind": "managed"})
        await self.bus.publish(topics.AGENT_DOWN, {"agent_id": agent_id, "reason": "deleted"})
        return True

    async def respawn(self, agent_id: str) -> dict:
        if self._external(agent_id):
            raise ValueError(f"{agent_id} is external: it runs in its own process")
        await self._shutdown(agent_id)
        return await self._spawn(agent_id)
    async def restore_all(self) -> list[dict]:
        return [await self.respawn(r["id"]) for r in db.list_agents(self.conn) if r["kind"] != "external"]
    async def start_core(self) -> list[str]:
        """Core agent types (AUTOSTART = True, e.g. email_router) always run: start one of each that has no live agent."""
        started = []
        for t in all_agent_types():
            if getattr(t, "AUTOSTART", False) and not self.live_agent_of(t.NAME):
                info = await self.create_agent(t.DESCRIPTION, [t.NAME])
                db.add_event(self.conn, "create_done", None, {"agent_id": info["agent_id"], "type": t.NAME, "goal_prompt": "core agent, started at boot"})
                started.append(info["agent_id"])
        return started

    async def health_check(self) -> list[str]:
        """Respawn agents marked 'up' whose server is gone or does not serve its card. Returns respawned ids."""
        revived = []
        for row in db.list_agents(self.conn):
            if row["kind"] == "external":
                await self._check_external(row)
            elif row["status"] == "up" and not await self._alive(row["id"], row["port"]):
                await self.stop_reason(row["id"], "health check failed")
                await self.respawn(row["id"])
                revived.append(row["id"])
        return revived
    # --- internals ---
    def _external(self, agent_id: str) -> bool:
        row = db.get_agent(self.conn, agent_id)
        return row is not None and row["kind"] == "external"
    async def _check_external(self, row) -> None:
        """Only probe the card, never spawn. Parked messages are retried by delivery every EXTERNAL_PARK_RETRY."""
        up = await self._card_ok(row["url"])
        if up and row["status"] != "up":
            db.set_agent_status(self.conn, row["id"], "up")
            await self.bus.publish(topics.AGENT_UP, {"agent_id": row["id"], "url": row["url"], "external": True})
        elif not up and row["status"] != "down":
            db.set_agent_status(self.conn, row["id"], "down")
            await self.stop_reason(row["id"], "external agent unreachable")
    async def _card_ok(self, url: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=2) as http:
                return (await http.get(f"{url}/.well-known/agent-card.json")).status_code == 200
        except Exception:
            return False
    async def stop_reason(self, agent_id: str, reason: str) -> None:
        await self.bus.publish(topics.AGENT_DOWN, {"agent_id": agent_id, "reason": reason})
    async def _alive(self, agent_id: str, port: int) -> bool:
        if agent_id not in self.live or self.live[agent_id][1].done():
            return False
        try:
            async with httpx.AsyncClient(timeout=2) as http:
                return (await http.get(f"http://{HOST}:{port}/.well-known/agent-card.json")).status_code == 200
        except Exception:
            return False
    def _bind(self, preferred: int | None) -> socket.socket:
        """Bind the stored port if free, otherwise the next free port from AGENT_BASE_PORT."""
        for port in ([preferred] if preferred else []) + list(range(config.AGENT_BASE_PORT, config.AGENT_BASE_PORT + 500)):
            sock = socket.socket()
            try:
                sock.bind((HOST, port))
                return sock
            except OSError:
                sock.close()
        raise RuntimeError("no free port for agent")
    async def _spawn(self, agent_id: str) -> dict:
        row = db.get_agent(self.conn, agent_id)
        spec = AgentSpec.from_dict(json.loads(row["spec_json"]))
        sock = self._bind(row["port"])
        port = sock.getsockname()[1]
        url = f"http://{HOST}:{port}"
        skills = [s for s in all_agent_types() if s.NAME in spec.skills]
        server = uvicorn.Server(uvicorn.Config(build_app(spec, skills, url, self.db_path), log_level="warning"))
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not server.started and not task.done():
            await asyncio.sleep(0.02)
        self.live[agent_id] = (server, task)
        db.set_agent_status(self.conn, agent_id, "up", port)
        info = {"agent_id": agent_id, "name": spec.name, "url": url, "skills": spec.skills}
        await self.bus.publish(topics.AGENT_UP, info)
        return info
    async def _shutdown(self, agent_id: str) -> None:
        server, task = self.live.pop(agent_id, (None, None))
        if server:
            server.should_exit = True
            await task
    async def _health_loop(self) -> None:
        while True:
            await asyncio.sleep(self.health_interval)
            try:
                await self.health_check()
            except Exception as e:
                db.add_event(self.conn, "factory.health_error", None, str(e))
    async def _on_delete(self, msg: Message) -> None:
        """factory.delete from the UI. The outcome is an event (agent_deleted, or delete_failed) the UI shows."""
        p = msg.payload
        if not await self.delete_agent(p["agent_id"]):
            db.add_event(self.conn, "delete_failed", p.get("request_id"), {"agent_id": p["agent_id"], "reason": "no such core agent"})
        await self.bus.ack(msg.id)

    async def _on_create(self, msg: Message) -> None:
        """factory.create. From the router it carries the planned type (no agent of it is running). From the UI it
        carries only a goal: plan it, and reuse a live agent of that type instead of starting a second one.
        Every outcome is recorded as an event (create_done / create_reused / create_failed) so the UI can show it."""
        p, rid = msg.payload, msg.payload.get("request_id")
        try:
            skills = p.get("skills")
            if skills is None:
                skills = await self.plan_type(p["goal_prompt"])
                live = skills and self.live_agent_of(skills[0])
                if live:
                    db.add_event(self.conn, "create_reused", rid, {"agent_id": live, "type": skills[0], "goal_prompt": p["goal_prompt"]})
                    await self.bus.ack(msg.id)
                    return
            info = await self.create_agent(p["goal_prompt"], skills) if skills else None
            if info:
                db.add_event(self.conn, "create_done", rid, {"agent_id": info["agent_id"], "type": info["skills"][0], "goal_prompt": p["goal_prompt"]})
            else:
                db.add_event(self.conn, "create_failed", rid, {"goal_prompt": p["goal_prompt"],
                                                              "reason": "no agent type can do this; the factory only starts the built-in types"})
        except Exception as e:
            await self.bus.nack(msg.id, str(e), True)
            return
        await self.bus.ack(msg.id)
