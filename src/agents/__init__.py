"""Agent-type registry. Agent types live in three folders:
- core/: services other agents rely on (email_router, notifier). The factory starts one of each at boot.
- internal/: managed demo skills the factory starts inside the core when a request first needs one.
- external/: types that only run as their own process (`uv run python -m src.agents.external <type> --port N`),
  registered by URL. The core never starts them itself, and the planner learns about them from their live Agent Card.
An agent type package exposes NAME, DESCRIPTION, EXAMPLES and `async def run(input: str) -> str`.
How run() ends maps onto A2A task states (src/a2a_layer/server.py):
- returns text          -> TASK_STATE_COMPLETED, the text as the task's artifact
- raises Rejected       -> TASK_STATE_REJECTED: the agent will not do this (outside its feature set); a reply, not an error
- raises NeedsInput     -> TASK_STATE_INPUT_REQUIRED: the agent asks a question; the answer continues the same task
- raises AgentError     -> TASK_STATE_FAILED, retryable or not (declared by the retry extension in the Agent Card)
"""
import importlib
import pkgutil
from pathlib import Path

HERE = Path(__file__).parent


class AgentError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


class Rejected(AgentError):
    """The request is outside this agent's feature set. The message says what it does handle."""
    def __init__(self, message: str):
        super().__init__(message, retryable=False)


class NeedsInput(AgentError):
    """One detail is missing. The message is the question; the user's answer arrives as a follow-up on the same task."""
    def __init__(self, question: str):
        super().__init__(question, retryable=False)


def _discover(folder: str) -> list:
    found = []
    for m in pkgutil.iter_modules([str(HERE / folder)]):
        if not m.ispkg:
            continue
        mod = importlib.import_module(f"{__name__}.{folder}.{m.name}")
        if all(hasattr(mod, a) for a in ("NAME", "DESCRIPTION", "run")):
            found.append(mod)
    return found


def core_agent_types() -> list:
    """Core services: always running (started at boot), other agents depend on them."""
    return _discover("core")


def managed_agent_types() -> list:
    """Managed demo skills: started by the factory on demand."""
    return _discover("internal")


def all_agent_types() -> list:
    """Everything the factory can start and the router knows without asking anyone: core + managed."""
    return core_agent_types() + managed_agent_types()


def external_agent_types() -> list:
    """Types that only run as an external process."""
    return _discover("external")


def launchable_agent_types() -> list:
    """Everything the external runner (and the UI's Launch) can start as its own process."""
    return all_agent_types() + external_agent_types()


def home(agent_type) -> str:
    """'core', 'internal' or 'external': the folder an agent type module lives in."""
    return agent_type.__name__.split(".")[2]
