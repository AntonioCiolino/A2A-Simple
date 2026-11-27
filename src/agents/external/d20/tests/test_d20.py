"""d20: dice roller that can email its roll through the email_router agent (agent to agent over A2A)."""
import random
import re
import pytest
from src.agents import AgentError, all_agent_types, external_agent_types, home, launchable_agent_types
from src.agents.external import d20 as d20_pkg
from src.agents.core.email_router import agent as email_router
from src.agents.external.d20 import agent as d20
from src.agents.testkit import check_contract, run, serve
from src.a2a_layer.client import send_task


def total(out):
    return int(out.split("\n")[0].rsplit("=", 1)[1])


def test_lives_in_external_and_the_factory_never_sees_it():
    assert d20_pkg in external_agent_types() and home(d20_pkg) == "external"
    assert "d20" not in {t.NAME for t in all_agent_types()}
    assert "d20" in {t.NAME for t in launchable_agent_types()}


def test_roll_uses_the_given_rng():
    assert d20.roll(3, 6, random.Random(1)) == d20.roll(3, 6, random.Random(1))


def test_plain_roll_without_a_notifier_still_rolls():
    out = run(d20, "roll a d20")  # no core at CORE_URL in tests: the notifier cannot be found
    first, second = out.split("\n")
    assert first.startswith("1d20:") and second.startswith("notification not sent (unreachable)")


async def test_plain_roll_is_announced_by_the_notifier_over_a2a(db_path):
    """d20 -> notifier: one agent-to-agent call per plain roll, recorded with its caller."""
    import json
    from src.agents.core.notifier import agent as notifier
    from src.store import db
    async with serve(notifier, db_path) as note, serve(d20, db_path, {"NOTIFIER_URL": note}) as dice:
        r = await send_task(dice, "m1", "roll 3d6", caller="orchestrator")
    first, second = r["text"].split("\n")
    assert r["status"] == "completed" and first.startswith("3d6:") and second == "notified"
    calls = [json.loads(e["body"]) for e in db.list_events(db.connect(db_path), 0) if e["kind"] == "a2a"]
    assert [(c["caller"], c["agent"], c["phase"]) for c in calls] == [
        ("orchestrator", "d20", "start"), ("d20", "notifier", "start"), ("d20", "notifier", "finish"), ("orchestrator", "d20", "finish")]
    assert json.loads(calls[1]["text"]) == {"title": "d20 roll", "body": first}


def test_plain_roll_is_one_d20():
    for _ in range(50):
        out = run(d20, "roll a d20")
        assert out.startswith("1d20:") and 1 <= total(out) <= 20
    assert run(d20, "roll for initiative").startswith("1d20:")


def test_count_sides_and_bonus():
    for _ in range(50):
        out = run(d20, "roll 2d6+3")
        rolls = [int(x) for x in re.search(r"\[(.*)\]", out).group(1).split(",")]
        assert out.startswith("2d6+3:") and all(1 <= r <= 6 for r in rolls) and total(out) == sum(rolls) + 3
    assert -1 <= total(run(d20, "1d4-2")) <= 2


def test_advantage_keeps_the_higher_and_disadvantage_the_lower():
    for _ in range(30):
        a, b, kept = map(int, re.search(r"\[(\d+), (\d+)\] -> (\d+)", run(d20, "roll a d20 with advantage")).groups())
        assert kept == max(a, b)
        a, b, kept = map(int, re.search(r"\[(\d+), (\d+)\] -> (\d+)", run(d20, "d20 at disadvantage")).groups())
        assert kept == min(a, b)


@pytest.mark.parametrize("text", ["roll 1000d6", "roll 1d1", "roll 0d6", "roll 1d5000"])
def test_absurd_dice_are_a_fatal_error(text):
    with pytest.raises(AgentError) as e:
        run(d20, text)
    assert not e.value.retryable


def test_email_words_after_the_dice_are_not_parsed_as_dice():
    """'email it to team 2' must not change the roll: only the text before 'email' is rolled."""
    assert d20.EMAIL_WORD.split("roll 1d6 and email it to 2d8", 1)[0].strip() == "roll 1d6 and"


async def test_a2a_contract(db_path):
    r = await check_contract(d20, db_path, "roll 3d6")
    assert r["text"].startswith("3d6:") and 3 <= total(r["text"]) <= 18


async def test_emails_the_roll_through_the_email_router_agent(db_path):
    async with serve(email_router, db_path) as mail, serve(d20, db_path, {"EMAIL_ROUTER_URL": mail}) as dice:
        r = await send_task(dice, "m1", "roll 2d6+3 and email it to sales")
    first, second = r["text"].split("\n")
    assert r["status"] == "completed" and first.startswith("2d6+3:") and 5 <= total(first) <= 15
    assert second.startswith("email: email routed to sales (sales@example.com) [from: d20; to: -] (notification not sent")


async def test_keeps_the_roll_when_the_email_agent_asks_or_is_down(db_path):
    async with serve(email_router, db_path) as mail, serve(d20, db_path, {"EMAIL_ROUTER_URL": mail}) as dice:
        r = await send_task(dice, "m1", "roll a d20 and email it to me")  # "me" is not a team
        assert r["status"] == "completed" and r["text"].startswith("1d20:") and "email not sent (input_required)" in r["text"]
    async with serve(d20, db_path, {"EMAIL_ROUTER_URL": "http://127.0.0.1:9"}) as dice:  # nothing listens there
        r = await send_task(dice, "m2", "roll a d20 and email it to sales")
    assert r["status"] == "completed" and "email not sent (unreachable)" in r["text"]
    async with serve(d20, db_path, {"EMAIL_ROUTER_URL": "", "CORE_URL": "http://127.0.0.1:9"}) as dice:  # no core to ask
        r = await send_task(dice, "m3", "roll a d20 and email it to sales")
    assert r["status"] == "completed" and "no live agent with the 'email' tag in the core registry" in r["text"]


async def test_finds_its_peer_by_capability_in_the_core_registry(monkeypatch):
    """Without EMAIL_ROUTER_URL, d20 asks the core's registry for Agent Cards tagged "email" and uses the first card's URL."""
    from fastapi import FastAPI
    import httpx as hx
    seen, cards = [], [{"name": "external-email_router", "skills": [{"id": "email_router", "tags": ["email_router", "email"]}],
                        "supportedInterfaces": [{"url": "http://127.0.0.1:9102", "protocolBinding": "JSONRPC"}]}]
    core = FastAPI()

    @core.get("/registry")
    def registry(tag: str = ""):
        seen.append(tag)
        return {"agents": cards}
    real = hx.AsyncClient
    from src.agents import peers
    monkeypatch.setattr(peers.httpx, "AsyncClient", lambda **kw: real(transport=hx.ASGITransport(app=core), **kw))
    monkeypatch.delenv("EMAIL_ROUTER_URL", raising=False)
    assert await d20.find_peer("http://core") == "http://127.0.0.1:9102" and seen == ["email"]
    cards.clear()
    assert await d20.find_peer("http://core") is None
    monkeypatch.setenv("EMAIL_ROUTER_URL", "http://override")
    assert await d20.find_peer("http://core") == "http://override"


async def test_the_full_chain_d20_email_router_notifier(db_path):
    """Two agent-to-agent A2A calls: d20 -> email_router -> notifier, each recorded as a2a events with its caller."""
    import json
    from src.agents.core.notifier import agent as notifier
    from src.store import db
    async with serve(notifier, db_path) as note, serve(email_router, db_path, {"NOTIFIER_URL": note}) as mail, \
            serve(d20, db_path, {"EMAIL_ROUTER_URL": mail}) as dice:
        r = await send_task(dice, "m1", "roll 2d6+3 and email it to billing", caller="orchestrator")
    assert r["status"] == "completed" and r["text"].endswith("[from: d20; to: -] (notified)")
    calls = [json.loads(e["body"]) for e in db.list_events(db.connect(db_path), 0) if e["kind"] == "a2a"]
    assert [(c["caller"], c["agent"], c["phase"]) for c in calls] == [
        ("orchestrator", "d20", "start"), ("d20", "email_router", "start"), ("email_router", "notifier", "start"),
        ("email_router", "notifier", "finish"), ("d20", "email_router", "finish"), ("orchestrator", "d20", "finish")]
    assert all(c["state"] == "completed" for c in calls if c["phase"] == "finish")
