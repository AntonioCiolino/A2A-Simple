"""A2A layer over real HTTP on an ephemeral port, with fake skills."""
import asyncio
import socket
import types

import httpx
import pytest
import uvicorn

from src.a2a_layer.client import send
from src.a2a_layer.server import build_app
from src.agents import AgentError


def fake(name, keyword, fn):
    return types.SimpleNamespace(NAME=name, DESCRIPTION=f"{name} skill", KEYWORDS=[keyword], run=fn)


calls = []


async def echo(text):
    calls.append(text)
    return f"echo:{text}"


async def flaky(text):
    raise AgentError("try later", retryable=True)


async def broken(text):
    raise AgentError("bad input", retryable=False)


SKILLS = [fake("echo", "echo", echo), fake("flaky", "flaky", flaky), fake("broken", "broken", broken)]


@pytest.fixture
async def url(tmp_path):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    base = f"http://127.0.0.1:{sock.getsockname()[1]}"
    spec = types.SimpleNamespace(name="tester", goal_prompt="test agent")
    app = build_app(spec, SKILLS, url=base, db_path=str(tmp_path / "t.db"))
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        await asyncio.sleep(0.02)
    calls.clear()
    yield base
    server.should_exit = True
    await task


async def test_echo(url):
    assert await send(url, "m1", "echo hello") == ("completed", "echo:echo hello", False)


async def test_retryable_failure(url):
    assert await send(url, "m2", "flaky") == ("failed", "retryable:try later", True)


async def test_fatal_failure(url):
    assert await send(url, "m3", "broken") == ("failed", "fatal:bad input", False)


async def test_duplicate_message_id_runs_once(url):
    first = await send(url, "dup", "echo once")
    second = await send(url, "dup", "echo once")
    assert first == second == ("completed", "echo:echo once", False)
    assert calls == ["echo once"]


async def test_card_lists_skills(url):
    async with httpx.AsyncClient() as http:
        card = (await http.get(f"{url}/.well-known/agent-card.json")).json()
    assert card["name"] == "tester"
    assert {s["id"] for s in card["skills"]} == {"echo", "flaky", "broken"}


async def test_unreachable_is_not_a_skill_failure():
    status, _, retryable = await send("http://127.0.0.1:1", "m4", "echo x", timeout=2)
    assert (status, retryable) == ("unreachable", True)


async def test_concurrent_duplicates_run_the_skill_once(tmp_path):
    """Negative: two copies of one message arrive at the same time while the skill is slow (it awaits I/O).
    The skill runs once and both copies get the same stored answer."""
    import asyncio, types
    from src.a2a_layer.server import SkillExecutor
    from src.store import db
    calls = []

    async def slow(text):
        calls.append(text)
        await asyncio.sleep(0.2)
        return f"done {len(calls)}"
    skill = types.SimpleNamespace(NAME="slow", DESCRIPTION="slow", EXAMPLES=[], run=slow)
    ex = SkillExecutor([skill], db.connect(str(tmp_path / "a.db")))
    msg = types.SimpleNamespace(message_id="same", metadata=None)
    ctx = types.SimpleNamespace(task_id="t", context_id="c", get_user_input=lambda: "x")
    a, b = await asyncio.gather(ex._locked_once(ctx, msg, None), ex._locked_once(ctx, msg, None))
    assert calls == ["x"] and a == b == {"state": "completed", "text": "done 1"}
