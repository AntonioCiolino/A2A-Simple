"""Deliberately failing skill, for demoing the sad path."""
from src.agents import AgentError

NAME = "boom"
DESCRIPTION = "Throws an error. 'retry' fails retryably, 'flaky' fails twice then succeeds, else fatal."
EXAMPLES = ['throw an error', 'boom', 'make it fail', 'explode on purpose', 'raise a failure', 'boom retry']  # sample requests; published in the Agent Card for routing
FLAKY_FAILURES = 2
_flaky_seen: dict[str, int] = {}


async def run(input: str) -> str:
    text = input.lower()
    if "flaky" in text:
        n = _flaky_seen.get(text, 0)
        if n < FLAKY_FAILURES:
            _flaky_seen[text] = n + 1
            raise AgentError(f"flaky failure {n + 1} of {FLAKY_FAILURES}", retryable=True)
        _flaky_seen.pop(text, None)
        return "flaky succeeded after retries"
    if "retry" in text:
        raise AgentError("boom (retryable)", retryable=True)
    raise AgentError("boom (fatal)", retryable=False)
