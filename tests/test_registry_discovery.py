"""A2A discovery: GET /registry serves live Agent Cards (filter by skill or tag), and add-ons register themselves."""
import asyncio
import os
import subprocess
import sys
import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from src import config
from src.agents.external import __main__ as runner
from src.agents.internal.email_router import agent as email_router
from src.agents.external.d20 import agent as d20
from src.agents.testkit import free_port, serve
from src.bus.sqlite_bus import SqliteBus
from src.store import db
from src.ui.app import create_app


@pytest.fixture
async def core(db_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", db_path)
    bus = SqliteBus(db.connect(db_path))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(bus)), base_url="http://core") as c:
        yield c
    await bus.close()


async def test_registry_returns_live_cards_filtered_by_tag_and_skill(core, db_path):
    async with serve(email_router, db_path) as mail, serve(d20, db_path) as dice:
        conn = db.connect(db_path)
        db.put_agent(conn, "ext-mail", {"skills": ["email_router"]}, None, "up", "external", mail)
        db.put_agent(conn, "ext-dice", {"skills": ["d20"]}, None, "up", "external", dice)
        db.put_agent(conn, "ext-gone", {"skills": ["d20"]}, None, "up", "external", "http://127.0.0.1:9")  # card unreachable
        db.put_agent(conn, "ext-down", {"skills": ["d20"]}, None, "down", "external", dice)  # marked down: not listed twice
        everyone = (await core.get("/registry")).json()["agents"]
        assert sorted(c["skills"][0]["id"] for c in everyone) == ["d20", "email_router"]
        tagged = (await core.get("/registry", params={"tag": "email"})).json()["agents"]
        assert [c["supportedInterfaces"][0]["url"] for c in tagged] == [mail]
        assert "email" in tagged[0]["skills"][0]["tags"]  # TAGS published in the Agent Card
        assert [c["name"] for c in (await core.get("/registry", params={"skill": "d20"})).json()["agents"]] == ["external-d20"]
        assert (await core.get("/registry", params={"tag": "nope"})).json() == {"agents": []}


async def test_an_add_on_registers_itself_with_the_core(db_path):
    """`python -m src.agents.external d20` with A2A_REGISTER=1 posts its own URL to CORE_URL once it is serving."""
    got = []
    fake = FastAPI()

    @fake.post("/agents/external")
    def register(body: dict):
        got.append(body["url"])
        return {"agent_id": "ext-d20-test"}
    core_port, port = free_port(), free_port()
    server = uvicorn.Server(uvicorn.Config(fake, port=core_port, log_level="warning"))
    task = asyncio.create_task(server.serve())
    env = {**os.environ, "A2A_DB": db_path, "A2A_REGISTER": "1", "CORE_URL": f"http://127.0.0.1:{core_port}"}
    p = subprocess.Popen([sys.executable, "-m", "src.agents.external", "d20", "--port", str(port)], env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            if got:
                break
            await asyncio.sleep(0.1)
        assert got == [f"http://127.0.0.1:{port}"]
    finally:
        p.kill(); p.wait()
        server.should_exit = True
        await task


async def test_registration_retries_until_the_core_is_up_and_stops_on_refusal(monkeypatch):
    calls = []

    class Client:
        def __init__(self, **kw): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        async def post(self, url, json):
            calls.append(url)
            if len(calls) < 3:
                raise httpx.ConnectError("core down")
            return httpx.Response(400, text="not an agent card")
    monkeypatch.setattr(runner.httpx, "AsyncClient", Client)
    assert await runner.register_with_core("http://me", "http://core", tries=5, every=0) is False
    assert len(calls) == 3  # two connection failures, then a refusal ends it
