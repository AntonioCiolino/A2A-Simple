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


def test_queue_enqueue_drain_persists():
    run(queue_handler, "enqueue a")
    run(queue_handler, "enqueue b")
    assert run(queue_handler, "drain") == "drained 2: a; b"
    assert run(queue_handler, "drain") == "drained 0: "
