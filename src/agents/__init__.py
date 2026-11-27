"""Agent-type registry. Each package in src/agents/ is one agent type.

An agent type package exposes NAME, DESCRIPTION, KEYWORDS (list[str]) and `async def run(input: str) -> str`.
An agent failure is reported over A2A as a failed task whose text starts `retryable:` or `fatal:`
followed by the reason.
"""
import importlib
import pkgutil


class AgentError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


def all_agent_types() -> list:
    found = []
    for m in pkgutil.iter_modules(__path__):
        mod = importlib.import_module(f"{__name__}.{m.name}")
        if all(hasattr(mod, a) for a in ("NAME", "DESCRIPTION", "KEYWORDS", "run")):
            found.append(mod)
    return found
