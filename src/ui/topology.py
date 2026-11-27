"""GET /topology: the live system as {nodes, links} for the graph view."""
from pathlib import Path
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
router = APIRouter()
STATIC = Path(__file__).with_name("static")
ASSETS = {"graph.js", "d3.v7.min.js"}
CORE = ("ui", "bus", "orchestrator", "factory")
CORE_LINKS = [("ui", "bus"), ("bus", "orchestrator"), ("bus", "factory")]
def build(agents: list[dict]) -> dict:
    """Pure: agent rows (as GET /agents returns them) -> graph. Agents hang off the bus; managed ones also off the factory."""
    nodes = [{"id": n, "type": n, "kind": "core", "status": "up", "queued": 0} for n in CORE]
    links = [{"source": s, "target": t} for s, t in CORE_LINKS]
    for a in agents:
        nodes.append({"id": a["id"], "type": "agent", "kind": a["kind"], "status": a["status"], "queued": a["queued"]})
        links.append({"source": "bus", "target": a["id"]})
        if a["kind"] != "external":
            links.append({"source": "factory", "target": a["id"]})
    return {"nodes": nodes, "links": links}
@router.get("/topology")
async def topology(request: Request) -> dict:
    """Contract: {nodes:[{id,type,kind,status,queued}], links:[{source,target}]}. Reuses the GET /agents handler (one source of truth)."""
    route = next(r for r in request.app.routes if getattr(r, "path", "") == "/agents" and "GET" in r.methods)
    return build(await route.endpoint())
@router.get("/static/{name}")
def asset(name: str):
    """Serves the graph assets (app.py mounts no static dir); whitelist, so no path traversal."""
    if name not in ASSETS:
        raise HTTPException(404, "no such asset")
    return FileResponse(STATIC / name, media_type="text/javascript")
