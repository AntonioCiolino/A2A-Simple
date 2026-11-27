"""GET /registry: A2A discovery. The live agents' Agent Cards, read from each agent's well-known URL, optionally filtered
by skill id or tag. Agents use it to find each other by capability ("who has the email tag?") instead of by a fixed URL."""
import asyncio
import httpx
from fastapi import APIRouter
from src import config
from src.store import db

router = APIRouter()


def agent_url(row) -> str | None:
    return row["url"] if row["kind"] == "external" else (f"http://127.0.0.1:{row['port']}" if row["port"] else None)


async def _card(http: httpx.AsyncClient, url: str) -> dict | None:
    try:
        r = await http.get(f"{url}/.well-known/agent-card.json")
        card = r.json()
    except (httpx.HTTPError, ValueError):
        return None  # unreachable or not JSON: not discoverable right now
    return card if r.status_code == 200 and isinstance(card, dict) and isinstance(card.get("skills"), list) else None


def matches(card: dict, skill: str | None, tag: str | None) -> bool:
    skills = [s for s in card["skills"] if isinstance(s, dict)]
    return (not skill or any(s.get("id") == skill for s in skills)) and \
           (not tag or any(tag in (s.get("tags") or []) for s in skills))


@router.get("/registry")
async def registry(skill: str | None = None, tag: str | None = None) -> dict:
    """{"agents": [Agent Card, ...]} for every agent marked up whose live card answers and matches `skill` / `tag`."""
    conn = db.connect(config.DB_PATH)
    try:
        urls = [u for u in (agent_url(r) for r in db.list_agents(conn) if r["status"] == "up") if u]
    finally:
        conn.close()
    async with httpx.AsyncClient(timeout=1.0) as http:
        cards = await asyncio.gather(*(_card(http, u) for u in urls))
    return {"agents": [c for c in cards if c and matches(c, skill, tag)]}
