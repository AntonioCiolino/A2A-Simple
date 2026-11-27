import asyncio

import pytest

from src import config
from src.agents import AgentError, all_agent_types
from src.agents.internal import boom, funds, grocery_price, queue_handler, route_call


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))


def run(skill, text):
    return asyncio.run(skill.run(text))


def test_registry_finds_all_five():
    names = {s.NAME for s in all_agent_types()}
    assert {"grocery_price", "route_call", "funds", "boom", "queue_handler"} <= names

def test_types_describe_themselves_and_have_no_keywords():
    for s in all_agent_types():
        assert s.DESCRIPTION and not hasattr(s, "KEYWORDS")
DOCS = ("README.md", "ARCHITECTURE.md", "OPERATIONS.md", "SECURITY.md")
def test_every_agent_is_its_own_project_with_tests_and_docs():
    """See src/agents/README.md: each agent folder carries its own tests and its four documents."""
    from pathlib import Path
    from src.agents import home, launchable_agent_types
    for t in launchable_agent_types():
        folder = Path("src/agents") / home(t) / t.NAME
        missing = [d for d in DOCS if not (folder / d).is_file() or (folder / d).stat().st_size < 200]
        assert not missing, f"{t.NAME} lacks {missing}"
        tests = list((folder / "tests").glob("test_*.py"))
        assert tests and "check_contract" in tests[0].read_text(), f"{t.NAME} has no tests using the A2A contract"
LAYERS = ("a2a_layer", "bus", "store", "orchestrator", "orchestrator/planner", "factory", "ui")
def test_every_core_layer_has_its_four_documents():
    """Each layer under src/ documents itself like an agent does: README, ARCHITECTURE, OPERATIONS, SECURITY."""
    from pathlib import Path
    for layer in LAYERS:
        folder = Path("src") / layer
        missing = [d for d in DOCS if not (folder / d).is_file() or (folder / d).stat().st_size < 200]
        assert not missing, f"src/{layer} lacks {missing}"
        tests = [w for w in (folder / "README.md").read_text().split() if w.startswith("tests/test_") and w.endswith(".py")]
        assert tests and all(Path(t).is_file() for t in tests), f"src/{layer}/README.md must name its existing test files"
