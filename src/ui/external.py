"""POST /agents/external: register an agent that runs in its own process."""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

router = APIRouter()


class ExternalAgent(BaseModel):
    url: str


@router.post("/agents/external")
async def register_external(body: ExternalAgent):
    raise HTTPException(501, "not implemented yet")
