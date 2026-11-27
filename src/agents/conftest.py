"""Fixtures for every agent project's tests: a private database per test (agents that store state, and the A2A
server's idempotency table, use it)."""
import pytest
from src import config


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "agent.db")


@pytest.fixture(autouse=True)
def private_db(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    monkeypatch.setenv("A2A_DB", db_path)
