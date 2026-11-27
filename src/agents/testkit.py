"""Test kit for agent projects. Each agent's own tests/ use it, so an agent tests like a standalone project:
- run(agent, text): call the skill directly (unit level).
- serve(agent): start the agent as its own A2A process (`python -m src.agents.external <type>`), yield its URL.
- check_contract(agent, sample, status): the checks every agent must pass over real A2A (card, task state, idempotency).
Nothing here imports the core (bus, orchestrator, UI)."""
import asyncio
import contextlib
import inspect
import os
import socket
import subprocess
import sys
import uuid
import httpx
from src.a2a_layer.client import send_task


def run(agent, text: str) -> str:
    return asyncio.run(agent.run(text))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.asynccontextmanager
async def serve(agent, db_path: str, env: dict | None = None):
    """The agent as a real OS process on a free port. NOTIFY_DESKTOP=0 so tests never pop desktop notifications."""
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    full_env = {**os.environ, "A2A_DB": db_path, "A2A_NO_DOTENV": "1", "NOTIFY_DESKTOP": "0", "A2A_REGISTER": "0", **(env or {})}
    p = subprocess.Popen([sys.executable, "-m", "src.agents.external", agent.NAME, "--port", str(port)],
                         env=full_env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(300):
            try:
                async with httpx.AsyncClient(timeout=0.5) as http:
                    if (await http.get(url + "/.well-known/agent-card.json")).status_code == 200:
                        break
            except httpx.HTTPError:
                pass
            if p.poll() is not None:
                raise AssertionError(f"{agent.NAME} exited with code {p.returncode}")
            await asyncio.sleep(0.1)
        else:
            raise AssertionError(f"{agent.NAME} did not start on {url}")
        yield url
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()


async def card(url: str) -> dict:
    async with httpx.AsyncClient(timeout=3) as http:
        return (await http.get(url + "/.well-known/agent-card.json")).json()


def check_exports(agent) -> None:
    """The plug-in interface the registry and the router rely on."""
    assert isinstance(agent.NAME, str) and agent.NAME.isidentifier()
    assert isinstance(agent.DESCRIPTION, str) and 10 <= len(agent.DESCRIPTION) <= 200
    assert 3 <= len(agent.EXAMPLES) <= 8 and all(isinstance(e, str) and 0 < len(e) <= 200 for e in agent.EXAMPLES)
    assert inspect.iscoroutinefunction(agent.run)


async def check_contract(agent, db_path: str, sample: str, status: str = "completed", env: dict | None = None) -> dict:
    """Over real A2A: the card publishes the skill, `sample` ends in `status`, and a duplicate message id is answered
    from the stored result (same text) instead of running the skill twice. Returns the first reply."""
    check_exports(agent)
    async with serve(agent, db_path, env) as url:
        c = await card(url)
        skill = next(s for s in c["skills"] if s["id"] == agent.NAME)
        assert skill["description"] == agent.DESCRIPTION and skill["examples"] == list(agent.EXAMPLES)
        assert c["capabilities"]["extensions"][0]["uri"].endswith("/ext/retry/v1")
        mid = uuid.uuid4().hex
        first = await send_task(url, mid, sample)
        assert first["status"] == status, first
        again = await send_task(url, mid, sample)
        assert (again["status"], again["text"]) == (first["status"], first["text"])
        return first
