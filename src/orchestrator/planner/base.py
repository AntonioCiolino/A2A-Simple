"""Planner interface and the shared JSON POST used by the HTTP planners."""
import httpx
from src import config
class PlannerUnavailable(Exception):
    pass
class Planner:
    async def plan(self, text: str, agent_types: dict[str, str], examples: dict[str, list[str]] | None = None) -> list[str]:
        """agent_types maps type name -> description; examples maps type name -> sample requests (from the Agent Cards).
        Returns at most one chosen type name."""
        raise NotImplementedError
async def post_json(url: str, body: dict, headers: dict | None = None) -> dict:
    try:
        async with httpx.AsyncClient(timeout=config.PLANNER_TIMEOUT) as http:
            r = await http.post(url, json=body, headers=headers)
            r.raise_for_status()
            data = r.json()
    except (httpx.HTTPError, ValueError) as e:  # connect, timeout, HTTP status, invalid JSON
        raise PlannerUnavailable(f"{type(e).__name__}: {e}") from e
    if not isinstance(data, dict):
        raise PlannerUnavailable("reply is not a JSON object")
    return data
