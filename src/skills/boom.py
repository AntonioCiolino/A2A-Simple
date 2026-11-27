"""Deliberately failing skill, for demoing the sad path."""
from src.skills import SkillError

NAME = "boom"
DESCRIPTION = "Throws an error. 'retry' fails retryably, 'flaky' fails twice then succeeds, else fatal."
KEYWORDS = ["boom", "error", "fail", "throw", "retry", "flaky"]
FLAKY_FAILURES = 2
_flaky_seen: dict[str, int] = {}


async def run(input: str) -> str:
    text = input.lower()
    if "flaky" in text:
        n = _flaky_seen.get(text, 0)
        if n < FLAKY_FAILURES:
            _flaky_seen[text] = n + 1
            raise SkillError(f"flaky failure {n + 1} of {FLAKY_FAILURES}", retryable=True)
        _flaky_seen.pop(text, None)
        return "flaky succeeded after retries"
    if "retry" in text:
        raise SkillError("boom (retryable)", retryable=True)
    raise SkillError("boom (fatal)", retryable=False)
