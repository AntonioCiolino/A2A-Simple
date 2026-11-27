"""Tests only: `rules` maps a substring of the text to a type name; `error` makes every call raise it."""
from .base import Planner
class StubPlanner(Planner):
    def __init__(self, rules: dict[str, str] | None = None, error: Exception | None = None):
        self.rules, self.error = rules or {}, error
    async def plan(self, text, agent_types, examples=None):
        if self.error:
            raise self.error
        low = text.lower()
        return [t for k, t in self.rules.items() if k in low and t in agent_types][:1]
