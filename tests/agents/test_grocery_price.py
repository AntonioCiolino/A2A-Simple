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


def test_grocery():
    assert run(grocery_price, "price of milk") == "milk costs $1.20"
    with pytest.raises(AgentError) as e:
        run(grocery_price, "price of unobtainium")
    assert e.value.retryable is False
