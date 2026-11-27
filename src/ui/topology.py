"""GET /topology: the live system as {nodes, links} for the graph view."""
from fastapi import APIRouter

router = APIRouter()


@router.get("/topology")
async def topology() -> dict:
    """Contract: {nodes:[{id,type,kind,status,queued}], links:[{source,target}]}. Stub: empty but valid."""
    return {"nodes": [], "links": []}
