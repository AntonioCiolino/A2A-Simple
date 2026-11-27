"""Phase 11: choice variants (B/C/D/E/ED), Agent Cards as the source of examples, and the routing negatives."""
import json
import pytest
from types import SimpleNamespace
from src.a2a_layer.card import make_card
from src.orchestrator.planner import LayaPlanner, PlannerUnavailable, catalog
import src.orchestrator.planner.cards as catalog_mod
from src.store import db
from tests.test_planner import TYPES, fake_laya

EX = {"grocery_price": ["price of milk"], "route_call": ["route call to sales"]}


def choice(label, conf=0.9) -> bytes:
    return json.dumps({"answers": {"route": {"type": "choice", "choice": label, "confidence": conf, "probabilities": {}}}}).encode()


async def test_choice_sends_one_question_with_examples_in_instructions_and_a_none_option():
    seen = []
    server, url = await fake_laya(choice("route_call"), seen)
    assert await LayaPlanner(url, variant="C").plan("call sales", TYPES, EX) == ["route_call"]
    server.close()
    [(_, body)] = seen
    q = body["questions"]["route"]
    assert list(body["questions"]) == ["route"] and q["type"] == "choice"
    assert set(q["criteria"]) == {*TYPES, "none"}
    assert "route call to sales" in q["instructions"] and "price of milk" in q["instructions"]


async def test_variant_b_leaves_examples_out():
    seen = []
    server, url = await fake_laya(choice("grocery_price"), seen)
    await LayaPlanner(url, variant="B").plan("milk", TYPES, EX)
    server.close()
    assert "price of milk" not in seen[0][1]["questions"]["route"]["instructions"]


async def test_variant_e_options_are_the_examples_and_description_without_them():
    seen = []
    server, url = await fake_laya(choice("route_call"), seen)
    assert await LayaPlanner(url, variant="E").plan("call sales", TYPES, {"route_call": ["a", "b", "c", "d"]}) == ["route_call"]
    server.close()
    crit = seen[0][1]["questions"]["route"]["criteria"]
    assert crit["route_call"] == "a; b; c" and crit["grocery_price"] == TYPES["grocery_price"] and "none" in crit
async def test_variant_ed_floor_rejects_low_confidence():
    server, url = await fake_laya(choice("grocery_price", 0.05))
    p = LayaPlanner(url, variant="ED")
    p._floors[(tuple(TYPES.items()), tuple((k, tuple(v)) for k, v in sorted(EX.items())))] = {"grocery_price": 0.4}
    assert await p.plan("x", TYPES, EX) == []
    server.close()
async def test_none_label_means_no_route():
    server, url = await fake_laya(choice("none"))
    assert await LayaPlanner(url, variant="C").plan("paint the moon", TYPES, EX) == []
    server.close()


async def test_unknown_label_is_unavailable():
    server, url = await fake_laya(choice("teleport"))
    with pytest.raises(PlannerUnavailable):
        await LayaPlanner(url, variant="C").plan("x", TYPES, EX)
    server.close()


@pytest.mark.parametrize("reply", [b'{"answers": {"route": {"choice": "route_call"}}}',
                                   b'{"answers": {"route": {"choice": "route_call", "confidence": "?"}}}',
                                   b'{"answers": {"other": {}}}', b"garbage"])
async def test_choice_garbage_is_unavailable(reply):
    server, url = await fake_laya(reply)
    with pytest.raises(PlannerUnavailable):
        await LayaPlanner(url, variant="C").plan("x", TYPES, EX)
    server.close()


async def test_empty_utterance_and_zero_agents_route_to_nothing_without_calling_laya():
    p = LayaPlanner("http://127.0.0.1:9/never")
    assert await p.plan("   ", TYPES, EX) == [] and await p.plan("price of milk", {}, {}) == []


async def test_very_long_utterance_is_truncated():
    seen = []
    server, url = await fake_laya(choice("grocery_price"), seen)
    assert await LayaPlanner(url, variant="C").plan("milk " * 50000, TYPES, EX) == ["grocery_price"]
    server.close()
    assert len(seen[0][1]["state"]) < 2000


async def test_variant_d_floor_rejects_low_confidence_for_that_type():
    server, url = await fake_laya(choice("grocery_price", 0.05))
    p = LayaPlanner(url, variant="D")
    p._floors[(tuple(TYPES.items()), tuple((k, tuple(v)) for k, v in sorted(EX.items())))] = {"grocery_price": 0.4}
    assert await p.plan("x", TYPES, EX) == []
    server.close()


async def test_variant_d_calibrates_with_each_example_left_out():
    seen = []
    ex = {"grocery_price": ["a", "b", "c", "d"], "route_call": ["e", "f"]}
    server, url = await fake_laya(choice("grocery_price", 0.8), seen)
    floors = await LayaPlanner(url, variant="D")._floor(TYPES, ex)
    server.close()
    asked = [(s[1]["state"], s[1]["questions"]["route"]["instructions"]) for s in seen]
    assert len(asked) == 6 and floors["grocery_price"] == pytest.approx(0.64)
    assert any(st.endswith("a") and "grocery_price: b; c; d" in ins for st, ins in asked)


async def test_catalog_has_builtin_examples_and_clean_drops_malformed(conn):
    types, ex = await catalog(conn)
    assert "grocery_price" in types and ex["funds"] and all(isinstance(e, str) for v in ex.values() for e in v)
    clean = catalog_mod.clean
    assert clean("not a list") == [] and clean([1, None, "", "  ", "ok"]) == ["ok"]
    assert len(clean(["x"] * 99)) == 8 and len(clean(["y" * 999])[0]) == 200


async def test_external_card_adds_a_new_type_and_duplicates_merge(conn, monkeypatch):
    db.put_agent(conn, "ext-1", {"name": "ext", "goal_prompt": "", "skills": ["weather", "funds"]}, None, "up", "external", "http://x")
    skills = [{"id": "weather", "description": "Weather forecasts", "examples": ["will it rain", 5]},
              {"id": "funds", "description": "dup, ignored", "examples": ["put 5 in alice's account"]}, {"nope": 1}, "junk"]

    async def fake(url):
        return skills
    monkeypatch.setattr(catalog_mod, "_skills", fake)
    monkeypatch.setattr(catalog_mod, "MAX_EXAMPLES", 50)  # room for the union whatever the size of funds.EXAMPLES
    types, ex = await catalog(conn)
    assert types["weather"] == "Weather forecasts" and ex["weather"] == ["will it rain"]
    assert types["funds"] != "dup, ignored"
    assert "put 5 in alice's account" in ex["funds"] and "add 50 to alice" in ex["funds"]


async def test_skill_id_none_is_dropped_because_it_is_the_reject_option(conn, monkeypatch):
    db.put_agent(conn, "ext-3", {"name": "ext", "goal_prompt": "", "skills": ["none"]}, None, "up", "external", "http://x")
    async def fake(url):
        return [{"id": "None", "description": "d", "examples": ["a"]}]
    monkeypatch.setattr(catalog_mod, "_skills", fake)
    types, _ = await catalog(conn)
    assert "none" not in {t.lower() for t in types}
async def test_down_external_agent_with_a_novel_type_stays_routable(conn):
    catalog_mod._cards.clear()
    db.put_agent(conn, "ext-2", {"name": "ext", "goal_prompt": "", "skills": ["weather"]}, None, "down", "external", "http://127.0.0.1:9")
    types, _ = await catalog(conn)
    assert "weather" in types and "funds" in types  # card never reachable: registry skill names, so the message parks
async def test_card_failure_keeps_last_good_skills(conn, monkeypatch):
    catalog_mod._cards.clear()
    url = "http://127.0.0.1:9"
    catalog_mod._cards[url] = (0.0, [{"id": "weather", "description": "forecasts", "examples": ["rain today?"]}])  # expired entry
    db.put_agent(conn, "ext-3", {"name": "ext", "goal_prompt": "", "skills": ["weather"]}, None, "down", "external", url)
    types, examples = await catalog(conn)
    assert types["weather"] == "forecasts" and examples["weather"] == ["rain today?"]
    types, examples = await catalog(conn)  # failure was cached as a fresh entry, still the good skills
    assert examples["weather"] == ["rain today?"]


def test_card_skill_carries_examples_and_none_is_fine():
    plain = SimpleNamespace(NAME="plain", DESCRIPTION="d")
    spec = SimpleNamespace(name="n", goal_prompt="g")
    assert list(make_card(spec, [plain], "http://x").skills[0].examples) == []
    from src.agents.internal.funds import agent as funds
    skill = make_card(spec, [funds], "http://x").skills[0]
    assert list(skill.examples) == funds.EXAMPLES and list(skill.tags) == ["funds"]
