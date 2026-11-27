"""POST /agents/external: register an agent that runs in its own process."""
import uuid
from urllib.parse import urlparse
import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from src import config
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
@router.post("/agents/external")
async def register_external(body: ExternalAgent):
    url = body.url.rstrip("/")
    card = await fetch_card(url)
    conn = db.connect(config.DB_PATH)
    try:
        for row in db.list_agents(conn):
            if row["kind"] == "external" and row["url"] == url:  # same URL again: no duplicate row
                return {"agent_id": row["id"], "url": url, "kind": "external", "status": row["status"]}
        skills = [s["id"] for s in card["skills"]]
        agent_id = f"ext-{skills[0]}-{uuid.uuid4().hex[:6]}"
        spec = {"name": card["name"], "goal_prompt": card.get("description", ""), "skills": skills}
        db.put_agent(conn, agent_id, spec, urlparse(url).port, "up", "external", url)
    finally:
        conn.close()
    return {"agent_id": agent_id, "url": url, "kind": "external", "status": "up"}
