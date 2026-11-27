"""Planner: LayaPlanner wire format and negative cases (fake Laya over real HTTP), StubPlanner, live Laya."""
import asyncio
import json
import socket
import pytest
from src import config
from src.orchestrator.planner import LayaPlanner, OpenAICompatPlanner, PlannerUnavailable, StubPlanner, make_planner
TYPES = {"grocery_price": "Look up grocery prices.", "route_call": "Route a phone call."}
async def fake_laya(reply: bytes, seen: list | None = None, delay: float = 0):
    async def handle(reader, writer):
        head = await reader.readuntil(b"\r\n\r\n")
        n = int(next(l.split(b":")[1] for l in head.split(b"\r\n") if l.lower().startswith(b"content-length")))
        if seen is not None:
            seen.append((head.split(b"\r\n")[0], json.loads(await reader.readexactly(n))))
        await asyncio.sleep(delay)
        writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\n\r\n" % len(reply) + reply)
        await writer.drain()
        writer.close()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = await asyncio.start_server(handle, sock=sock)
    return server, f"http://127.0.0.1:{sock.getsockname()[1]}/v1/systemone"
def answers(**scores) -> bytes:
    return json.dumps({"answers": {k: {"type": "noul", "noul": v} for k, v in scores.items()}}).encode()
async def test_one_post_with_state_and_one_noul_question_per_type():
    seen = []
    server, url = await fake_laya(answers(grocery_price=0.9, route_call=0.1), seen)
    assert await LayaPlanner(url, variant="A").plan("price of milk", TYPES) == ["grocery_price"]
    server.close()
    [(line, body)] = seen
    assert line.startswith(b"POST /v1/systemone")
    assert "price of milk" in body["state"]
    assert set(body["questions"]) == set(TYPES)
    q = body["questions"]["route_call"]
    assert q["type"] == "noul" and TYPES["route_call"] in q["instructions"]
async def test_best_type_only_and_none_below_threshold():
    server, url = await fake_laya(answers(grocery_price=0.7, route_call=0.8))
    assert await LayaPlanner(url, variant="A").plan("x", TYPES) == ["route_call"]
    server.close()
    server, url = await fake_laya(answers(grocery_price=0.1, route_call=0.2))
    assert await LayaPlanner(url, variant="A").plan("dance", TYPES) == []
    server.close()
async def test_laya_down_is_unavailable():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(PlannerUnavailable):
        await LayaPlanner(f"http://127.0.0.1:{port}/v1/systemone", variant="A").plan("x", TYPES)
@pytest.mark.parametrize("reply", [
    b"not json at all", b"[1,2]", b"{}", b'{"answers": {}}', b'{"answers": []}',
    b'{"answers": {"grocery_price": {"type": "noul"}, "route_call": {"noul": 0.1}}}',  # missing score
    b'{"answers": {"grocery_price": {"noul": "high"}, "route_call": {"noul": 0.1}}}',  # not a number
    b'{"answers": {"grocery_price": {"noul": 0.9}}}',                                  # a type unanswered
])
async def test_garbage_or_empty_answer_is_unavailable_not_no_route(reply):
    server, url = await fake_laya(reply)
    with pytest.raises(PlannerUnavailable):
        await LayaPlanner(url, variant="A").plan("x", TYPES)
    server.close()
async def test_timeout_is_unavailable(monkeypatch):
    monkeypatch.setattr(config, "PLANNER_TIMEOUT", 0.2)
    server, url = await fake_laya(answers(grocery_price=1, route_call=0), delay=3)
    with pytest.raises(PlannerUnavailable):
        await LayaPlanner(url, variant="A").plan("x", TYPES)
    server.close()
async def test_http_error_status_is_unavailable():
    async def handle(reader, writer):
        await reader.readuntil(b"\r\n\r\n")
        writer.write(b"HTTP/1.1 500 Oops\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()
        writer.close()
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = await asyncio.start_server(handle, sock=sock)
    with pytest.raises(PlannerUnavailable):
        await LayaPlanner(f"http://127.0.0.1:{sock.getsockname()[1]}/", variant="A").plan("x", TYPES)
    server.close()
async def test_stub_planner_and_selection(monkeypatch):
    assert await StubPlanner({"milk": "grocery_price"}).plan("Milk?", TYPES) == ["grocery_price"]
    assert await StubPlanner({"milk": "nope"}).plan("milk", TYPES) == []
    with pytest.raises(PlannerUnavailable):
        await StubPlanner(error=PlannerUnavailable("down")).plan("x", TYPES)
    assert isinstance(make_planner("laya"), LayaPlanner) and isinstance(make_planner("openai"), OpenAICompatPlanner)
    monkeypatch.setattr(config, "PLANNER_STUB_RULES", '{"milk": "grocery_price"}')
    assert await make_planner("stub").plan("milk", TYPES) == ["grocery_price"]
    with pytest.raises(ValueError):
        make_planner("keywords")
def _laya_up() -> bool:
    try:
        socket.create_connection(("127.0.0.1", 9931), 0.5).close()
        return True
    except OSError:
        return False
@pytest.mark.skipif(not _laya_up(), reason="Laya not running on :9931 (see .agents/tasks/phases-7-10/notes.md)")
async def test_live_laya_routes_clear_requests():
    from src.orchestrator.planner import catalog
    from src.store import db
    types, ex = await catalog(db.connect(":memory:"))
    p = LayaPlanner()
    for text, expect in (("what is the price of milk?", ["grocery_price"]), ("throw an error", ["boom"]),
                         ("enqueue seed item", ["queue_handler"]), ("what is the weather", [])):
        assert await p.plan(text, types, ex) == expect, text
def chat(content) -> bytes:
    return json.dumps({"choices": [{"message": {"role": "assistant", "content": content}}]}).encode()
@pytest.mark.parametrize("content,expect", [("route_call", ["route_call"]), ("  Grocery_Price.\n", ["grocery_price"]), ("none", [])])
async def test_openai_compat_picks_one_type_or_none(monkeypatch, content, expect):
    seen = []
    server, url = await fake_laya(chat(content), seen)
    monkeypatch.setattr(config, "OPENAI_BASE_URL", url.rsplit("/", 2)[0] + "/v1")
    assert await OpenAICompatPlanner().plan("x", TYPES) == expect
    server.close()
    [(line, body)] = seen
    assert line.startswith(b"POST /v1/chat/completions") and body["model"] == config.OPENAI_MODEL
@pytest.mark.parametrize("reply", [b"garbage", b"{}", b'{"choices": []}', chat("")])
async def test_openai_compat_garbage_or_empty_is_unavailable(monkeypatch, reply):
    server, url = await fake_laya(reply)
    monkeypatch.setattr(config, "OPENAI_BASE_URL", url.rsplit("/", 2)[0] + "/v1")
    with pytest.raises(PlannerUnavailable):
        await OpenAICompatPlanner().plan("x", TYPES)
    server.close()
def _ollama_has_model() -> bool:
    try:
        import httpx
        return any(m["name"] == config.OPENAI_MODEL for m in httpx.get("http://127.0.0.1:11434/api/tags", timeout=1).json()["models"])
    except Exception:
        return False
@pytest.mark.skipif(not _ollama_has_model(), reason="no Ollama with OPENAI_MODEL on :11434")
async def test_live_qwen_routes_the_five_types(monkeypatch):
    from src.orchestrator.planner import agent_types
    monkeypatch.setattr(config, "PLANNER_TIMEOUT", 60)
    p = OpenAICompatPlanner()
    for text, expect in (("price of eggs", ["grocery_price"]), ("add 10 to alice", ["funds"]), ("route a call to bob", ["route_call"]),
                         ("throw an error", ["boom"]), ("drain the queue", ["queue_handler"]), ("what is the weather", [])):
        assert await p.plan(text, agent_types()) == expect, text
