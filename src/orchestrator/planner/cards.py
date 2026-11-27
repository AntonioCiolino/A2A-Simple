"""What the planner may route to, read from Agent Cards: the cards of the built-in agent types (src/a2a_layer/card.py)
plus the live card of every registered external agent. A new agent type needs no planner change: its card is enough."""
import json
import time
from types import SimpleNamespace
import httpx
from src.a2a_layer.card import make_card
from src.agents import all_agent_types
from src.store import db
MAX_EXAMPLES, MAX_EXAMPLE_LEN, CARD_TTL = 8, 200, 30.0
_cards: dict[str, tuple[float, list]] = {}  # url -> (fetched at, skills)
def clean(examples) -> list[str]:
    """Malformed examples (not a list, non-strings, empty, huge) are dropped, never an error."""
    if not isinstance(examples, list):
        return []
    return [e.strip()[:MAX_EXAMPLE_LEN] for e in examples if isinstance(e, str) and e.strip()][:MAX_EXAMPLES]
async def _skills(url: str) -> list:
    """Skills of the card at url. A failed fetch keeps the last good skills (an agent that is down stays routable, so its
    messages park); with none ever fetched it returns [] and catalog() falls back to the skill names in the registry."""
    if url in _cards and time.monotonic() - _cards[url][0] < CARD_TTL:
        return _cards[url][1]
    try:
        async with httpx.AsyncClient(timeout=1.0) as http:
            skills = (await http.get(f"{url}/.well-known/agent-card.json")).json()["skills"]
        skills = skills if isinstance(skills, list) else []
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        skills = _cards[url][1] if url in _cards else []
    _cards[url] = (time.monotonic(), skills)
    return skills
async def catalog(conn) -> tuple[dict[str, str], dict[str, list[str]]]:
    """(type -> description, type -> example requests). Duplicate type ids merge: first description, union of examples."""
    cards = [make_card(SimpleNamespace(name=m.NAME, goal_prompt=m.DESCRIPTION), [m], "http://localhost") for m in all_agent_types()]
    skills = [{"id": s.id, "description": s.description, "examples": list(s.examples)} for c in cards for s in c.skills]
    for row in db.list_agents(conn):
        if row["kind"] == "external" and row["url"]:
            got = [s for s in await _skills(row["url"]) if isinstance(s, dict)]
            if not got:  # card never reachable: the skill names the agent registered with still make its type routable
                try:
                    got = [{"id": n} for n in json.loads(row["spec_json"]).get("skills", []) if isinstance(n, str)]
                except (ValueError, AttributeError):
                    got = []
            skills += got
    types, examples = {}, {}
    for s in skills:
        if isinstance(s.get("id"), str) and s["id"] and s["id"].lower() != "none":  # "none" is the reject option
            types.setdefault(s["id"], s.get("description") if isinstance(s.get("description"), str) else s["id"])
            examples[s["id"]] = list(dict.fromkeys(examples.get(s["id"], []) + clean(s.get("examples"))))[:MAX_EXAMPLES]
    return types, examples
