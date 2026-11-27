"""External-only agent types, plus the runner that starts any agent type as its own A2A process (__main__.py).
Each sub-package is one type. Run one: `uv run python -m src.agents.external d20 --port 9310`, then register it with
`POST /agents/external {"url": "http://127.0.0.1:9310"}` (or use Launch in the UI)."""
