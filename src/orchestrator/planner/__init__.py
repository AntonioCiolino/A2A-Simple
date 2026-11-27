"""Planner: which agent type should handle a request. Single hop: the list holds at most one type.
Pick one with PLANNER=laya|openai|cascade|stub. PlannerUnavailable (down, timeout, unusable reply) means "ask again
later"; an empty list means "no agent type fits", which the router turns into a dead no_route."""
import json
from src import config
from .base import Planner, PlannerUnavailable
from .cards import catalog
from .cascade import CascadePlanner
from .laya import LayaPlanner
from .openai_compat import OpenAICompatPlanner
from .stub import StubPlanner
__all__ = ["Planner", "PlannerUnavailable", "LayaPlanner", "CascadePlanner", "OpenAICompatPlanner", "StubPlanner", "make_planner", "agent_types", "catalog"]
def make_planner(kind: str | None = None) -> Planner:
    kind = kind or config.PLANNER
    if kind == "laya":
        return LayaPlanner()
    if kind == "openai":
        return OpenAICompatPlanner()
    if kind == "cascade":
        return CascadePlanner()
    if kind == "stub":  # rules come from PLANNER_STUB_RULES (JSON); tests set it, the app never matches keywords itself
        return StubPlanner(json.loads(config.PLANNER_STUB_RULES))
    raise ValueError(f"unknown PLANNER {kind!r} (laya|openai|cascade|stub)")
def agent_types() -> dict[str, str]:
    """Agent type name -> DESCRIPTION, the only input the planner gets about the types."""
    from src.agents import all_agent_types
    return {s.NAME: s.DESCRIPTION for s in all_agent_types()}
