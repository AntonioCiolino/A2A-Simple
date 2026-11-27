"""GET /topology: the live system as {nodes, links} for the graph view."""
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from src import config
router = APIRouter()
STATIC = Path(__file__).with_name("static")
ASSETS = {"graph.js": "text/javascript", "d3.v7.min.js": "text/javascript", "icon.svg": "image/svg+xml", "icon-180.png": "image/png"}  # name -> media type
CORE = ("ui", "bus", "orchestrator", "factory")
CORE_LINKS = [("ui", "bus"), ("bus", "orchestrator"), ("bus", "factory")]
ABOUT = {"ui": "Web UI and HTTP API: publishes requests to the bus and streams events and results back",
         "bus": "Durable message bus: the single source of truth for every message (retry, park, dead letters)",
         "orchestrator": "Router and delivery LangGraphs: picks the agent for a request and calls it over A2A (click to expand)",
         "factory": "Starts and supervises managed agents; health-checks external ones",
         "laya": "Planner: Laya, a small local classifier, picks the agent type first",
         "openai": "Planner: OpenAI-compatible model, decides when Laya is unsure or says none"}
PLANNERS = {"laya": ["laya"], "openai": ["openai"], "cascade": ["laya", "openai"]}  # PLANNER -> planner nodes (stub: none)


def build(agents: list[dict], planners: list[str] | None = None) -> dict:
    """Pure: agent rows (as GET /agents returns them) -> graph. Agents hang off the bus; managed ones also off the factory."""
    nodes = [{"id": n, "type": n, "kind": "core", "status": "up", "queued": 0, "name": n, "description": ABOUT[n], "home": "system"} for n in CORE]
    links = [{"source": s, "target": t} for s, t in CORE_LINKS]
    for p in planners or []:  # the orchestrator asks these which agent fits; they are not on the bus
        nodes.append({"id": p, "type": "planner", "kind": "planner", "status": "up", "queued": 0, "name": p, "description": ABOUT[p], "home": "system"})
        links.append({"source": "orchestrator", "target": p})
    for a in agents:
        nodes.append({"id": a["id"], "type": "agent", "kind": a["kind"], "status": a["status"], "queued": a["queued"],
                      "name": a.get("type") or a["id"], "description": a.get("description", ""), "home": a.get("home", "")})
        links.append({"source": "bus", "target": a["id"]})
        if a["kind"] != "external":
            links.append({"source": "factory", "target": a["id"]})
    return {"nodes": nodes, "links": links}
@router.get("/topology")
async def topology(request: Request) -> dict:
    """Contract: {nodes:[{id,type,kind,status,queued,name,description,home}], links:[{source,target}]}. Reuses the GET /agents handler (one source of truth)."""
    route = next(r for r in request.app.routes if getattr(r, "path", "") == "/agents" and "GET" in r.methods)
    return build(await route.endpoint(), PLANNERS.get(config.PLANNER, []))
@router.get("/static/{name}")
def asset(name: str):
    """Serves the graph assets and the app icon (app.py mounts no static dir); whitelist, so no path traversal."""
    if name not in ASSETS:
        raise HTTPException(404, "no such asset")
    return FileResponse(STATIC / name, media_type=ASSETS[name])
