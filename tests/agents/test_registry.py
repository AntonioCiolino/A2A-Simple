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


def test_registry_finds_all_five():
    names = {s.NAME for s in all_agent_types()}
    assert {"grocery_price", "route_call", "funds", "boom", "queue_handler"} <= names

def test_keyword_matching():
    hits = [s.NAME for s in all_agent_types() if any(k in "price of milk" for k in s.KEYWORDS)]
    assert hits == ["grocery_price"]
