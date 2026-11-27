"""Build docs/diagrams/README.md from the .mmd sources (one Mermaid block per diagram), and optionally SVGs.

    uv run python docs/diagrams/build.py          # README.md only
    uv run python docs/diagrams/build.py --svg    # also docs/diagrams/svg/*.svg via npx @mermaid-js/mermaid-cli

Edit the .mmd files, never README.md: tests/test_diagrams.py fails when README.md is stale."""
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent

INTRO = """# System diagrams

Mermaid sources live next to this file as `NN-name.mmd`; this page is generated from them by `build.py` (do not edit it by hand).
GitHub, VS Code and Kiro render the blocks below. `uv run python docs/diagrams/build.py --svg` also writes `svg/*.svg` for slides (gitignored: generated locally).

The orchestrator's two LangGraphs (router, delivery) are drawn from the code itself in [../orchestrator-graph.md](../orchestrator-graph.md).
"""


def sources() -> list[Path]:
    return sorted(HERE.glob("[0-9][0-9]-*.mmd"))


def title(src: str, path: Path) -> str:
    m = re.search(r"^title:\s*(.+)$", src, re.M)
    return m.group(1).strip() if m else path.stem


def render() -> str:
    parts = [INTRO, "## Contents\n"]
    items = [(p, p.read_text().strip()) for p in sources()]
    parts += [f"{i}. [{title(s, p)}](#{p.stem}) (`{p.name}`)" for i, (p, s) in enumerate(items, 1)]
    for p, s in items:
        parts.append(f'\n<a id="{p.stem}"></a>\n## {title(s, p)}\n\nSource: [`{p.name}`]({p.name})\n\n```mermaid\n{s}\n```')
    return "\n".join(parts) + "\n"


def main() -> None:
    (HERE / "README.md").write_text(render())
    print(f"wrote {HERE / 'README.md'} ({len(sources())} diagrams)")
    if "--svg" in sys.argv:
        out = HERE / "svg"
        out.mkdir(exist_ok=True)
        for p in sources():
            subprocess.run(["npx", "-y", "-p", "@mermaid-js/mermaid-cli@11", "mmdc", "-q", "-i", str(p),
                            "-o", str(out / f"{p.stem}.svg"), "-b", "white"], check=True)
            print("rendered", out / f"{p.stem}.svg")


if __name__ == "__main__":
    main()
