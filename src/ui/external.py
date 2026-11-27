"""POST /agents/external: register an agent that runs in its own process.
POST /agents/external/launch and /{id}/stop start and stop one as a detached process the core does not supervise."""
import asyncio
import os
import signal
import socket
import subprocess
import sys
import uuid
from pathlib import Path
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from src import config
from src.agents import all_agent_types
from src.store import db
router = APIRouter()
class ExternalAgent(BaseModel):
    url: str
async def fetch_card(url: str) -> dict:
    """The Agent Card at `url`, or HTTPException 400 when it is unreachable or not an A2A card."""
    if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
        raise HTTPException(400, "url must be http(s)://host:port")
    try:
        async with httpx.AsyncClient(timeout=3) as http:
            r = await http.get(f"{url}/.well-known/agent-card.json")
        card = r.json()
    except Exception as e:
        raise HTTPException(400, f"cannot read an Agent Card at {url}: {type(e).__name__}")
    skills = card.get("skills") if isinstance(card, dict) else None
    if r.status_code != 200 or not isinstance(card.get("name"), str) or not isinstance(skills, list) \
            or not skills or not all(isinstance(s, dict) and isinstance(s.get("id"), str) for s in skills):
        raise HTTPException(400, f"{url} did not return an A2A Agent Card with a name and skills")
    return card
def register(url: str, card: dict) -> dict:
    """Store the agent behind `url` (once per URL) and mark it up."""
    conn = db.connect(config.DB_PATH)
    try:
        for row in db.list_agents(conn):
            if row["kind"] == "external" and row["url"] == url:  # same URL again: no duplicate row
                db.set_agent_status(conn, row["id"], "up")
                return {"agent_id": row["id"], "url": url, "kind": "external", "status": "up"}
        skills = [s["id"] for s in card["skills"]]
        agent_id = f"ext-{skills[0]}-{uuid.uuid4().hex[:6]}"
        spec = {"name": card["name"], "goal_prompt": card.get("description", ""), "skills": skills}
        db.put_agent(conn, agent_id, spec, urlparse(url).port, "up", "external", url)
    finally:
        conn.close()
    return {"agent_id": agent_id, "url": url, "kind": "external", "status": "up"}
@router.post("/agents/external")
async def register_external(body: ExternalAgent):
    url = body.url.rstrip("/")
    return register(url, await fetch_card(url))
class Launch(BaseModel):
    type: str
    port: int
def runtime() -> Path:
    """Pidfiles and logs of launched agents: `runtime/` next to the database (gitignored)."""
    d = Path(config.DB_PATH).resolve().parent / "runtime"
    d.mkdir(exist_ok=True)
    return d
def port_busy(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0
def ours(pid: int) -> bool:
    """True when `pid` is a live external agent process (guards against a stale pidfile and pid reuse)."""
    try:
        os.waitpid(pid, os.WNOHANG)  # reap it when we are its parent, else it stays a zombie
    except ChildProcessError:
        pass
    out = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True).stdout
    return "src.agents.external" in out
@router.get("/agents/types")
def agent_types():
    return sorted(t.NAME for t in all_agent_types())
@router.post("/agents/external/launch")
async def launch_external(body: Launch):
    if body.type not in {t.NAME for t in all_agent_types()}:
        raise HTTPException(400, f"unknown agent type '{body.type}'")
    if not 1024 <= body.port <= 65535:
        raise HTTPException(400, "port must be 1024-65535")
    if port_busy(body.port):
        raise HTTPException(409, f"port {body.port} is already in use")
    url = f"http://127.0.0.1:{body.port}"
    log = open(runtime() / f"{body.type}-{body.port}.log", "ab")
    p = subprocess.Popen([sys.executable, "-m", "src.agents.external", body.type, "--port", str(body.port)],
                         env={**os.environ, "A2A_DB": str(Path(config.DB_PATH).resolve())}, stdout=log, stderr=log,
                         stdin=subprocess.DEVNULL, start_new_session=True)  # own process group, outside the core's supervision
    log.close()
    (runtime() / f"{body.port}.pid").write_text(str(p.pid))
    for _ in range(100):  # up to ~10 s for the Agent Card
        if p.poll() is not None:
            break
        try:
            return register(url, await fetch_card(url))
        except HTTPException:
            await asyncio.sleep(0.1)
    if p.poll() is None:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    (runtime() / f"{body.port}.pid").unlink(missing_ok=True)
    raise HTTPException(502, f"agent did not start, see runtime/{body.type}-{body.port}.log")
@router.post("/agents/external/{agent_id}/stop")
async def stop_external(agent_id: str):
    conn = db.connect(config.DB_PATH)
    try:
        row = db.get_agent(conn, agent_id)
        if not row or row["kind"] != "external":
            raise HTTPException(404, "no such external agent")
        pidfile = runtime() / f"{row['port']}.pid"
        pid = int(pidfile.read_text()) if pidfile.exists() and pidfile.read_text().isdigit() else 0
        if not pid or not ours(pid):
            pidfile.unlink(missing_ok=True)
            raise HTTPException(409, "not launched by the core (or already stopped): stop it where it was started")
        os.killpg(pid, signal.SIGTERM)
        for _ in range(50):
            if not ours(pid):
                break
            await asyncio.sleep(0.1)
        else:
            os.killpg(pid, signal.SIGKILL)
        pidfile.unlink(missing_ok=True)
        db.set_agent_status(conn, agent_id, "down")
    finally:
        conn.close()
    return {"agent_id": agent_id, "status": "down"}
