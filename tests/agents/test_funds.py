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


def test_funds_and_overdraft():
    assert run(funds, "add 50 to alice") == "alice balance is 50.00"
    assert run(funds, "remove 20 from alice") == "alice balance is 30.00"
    with pytest.raises(AgentError) as e:
        run(funds, "remove 100 from alice")
    assert e.value.retryable is False
    assert run(funds, "add 0 to alice") == "alice balance is 30.00"
