import asyncio

import pytest

from src import config
from src.agents import AgentError, all_agent_types
from src.agents import boom, funds, grocery_price, queue_handler, route_call


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))


def run(skill, text):
    return asyncio.run(skill.run(text))


def test_boom_retryable_flags():
    with pytest.raises(AgentError) as e:
        run(boom, "retry please")
    assert e.value.retryable is True
    with pytest.raises(AgentError) as e:
        run(boom, "explode")
    assert e.value.retryable is False

def test_boom_flaky_succeeds_after_n():
    for _ in range(boom.FLAKY_FAILURES):
        with pytest.raises(AgentError) as e:
            run(boom, "flaky job")
        assert e.value.retryable is True
    assert "succeeded" in run(boom, "flaky job")
