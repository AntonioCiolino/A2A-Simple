"""Agents meeting the core: an external agent started from the command line becomes routable once registered.
(Each agent's own behaviour is tested in its package: src/agents/<internal|external>/<type>/tests/.)"""
import pytest
from src import config
from src.agents.external import d20
from src.agents.testkit import serve
from src.orchestrator.planner import catalog
from src.store import db
from src.ui.external import fetch_card, register


async def test_d20_runs_from_the_command_line_and_becomes_routable(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    conn = db.connect(db_path)
    try:
        types, _ = await catalog(conn)
        assert "d20" not in types  # not running: the router does not know it
        async with serve(d20, db_path) as url:
            agent = register(url, await fetch_card(url))
            assert agent["agent_id"].startswith("ext-d20-") and db.get_agent(conn, agent["agent_id"])["kind"] == "external"
            types, examples = await catalog(conn)
            assert "d20" in types and "roll a d20" in examples["d20"]
    finally:
        conn.close()
