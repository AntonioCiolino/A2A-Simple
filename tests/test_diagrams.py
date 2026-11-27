"""docs/diagrams: README.md is generated from the .mmd sources and must not go stale; each source names its diagram type."""
import importlib.util
from pathlib import Path

HERE = Path(__file__).parent.parent / "docs" / "diagrams"
KINDS = ("flowchart", "sequenceDiagram", "stateDiagram-v2")


def build():
    spec = importlib.util.spec_from_file_location("diagrams_build", HERE / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_readme_matches_the_sources():
    assert (HERE / "README.md").read_text() == build().render(), "run: uv run python docs/diagrams/build.py"


def test_every_source_has_a_title_and_a_known_diagram_type():
    srcs = build().sources()
    assert len(srcs) >= 10
    for p in srcs:
        text = p.read_text()
        assert text.startswith("---\ntitle: "), p.name
        body = text.split("---", 2)[2].lstrip()
        assert body.startswith(KINDS), p.name
