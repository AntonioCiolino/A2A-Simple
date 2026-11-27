import asyncio

import pytest

from src import config
from src.skills import SkillError, all_skills
from src.skills import boom, funds, grocery_price, queue_handler, route_call


@pytest.fixture(autouse=True)
def db(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", str(tmp_path / "t.db"))


def run(skill, text):
    return asyncio.run(skill.run(text))


def test_registry_finds_all_five():
    names = {s.NAME for s in all_skills()}
    assert {"grocery_price", "route_call", "funds", "boom", "queue_handler"} <= names


def test_keyword_matching():
    hits = [s.NAME for s in all_skills() if any(k in "price of milk" for k in s.KEYWORDS)]
    assert hits == ["grocery_price"]


def test_grocery_and_route():
    assert run(grocery_price, "price of milk") == "milk costs $1.20"
    assert "sales" in run(route_call, "route call to sales")
    with pytest.raises(SkillError) as e:
        run(grocery_price, "price of unobtainium")
    assert e.value.retryable is False


def test_funds_and_overdraft():
    assert run(funds, "add 50 to alice") == "alice balance is 50.00"
    assert run(funds, "remove 20 from alice") == "alice balance is 30.00"
    with pytest.raises(SkillError) as e:
        run(funds, "remove 100 from alice")
    assert e.value.retryable is False
    assert run(funds, "add 0 to alice") == "alice balance is 30.00"


def test_boom_retryable_flags():
    with pytest.raises(SkillError) as e:
        run(boom, "retry please")
    assert e.value.retryable is True
    with pytest.raises(SkillError) as e:
        run(boom, "explode")
    assert e.value.retryable is False


def test_boom_flaky_succeeds_after_n():
    for _ in range(boom.FLAKY_FAILURES):
        with pytest.raises(SkillError) as e:
            run(boom, "flaky job")
        assert e.value.retryable is True
    assert "succeeded" in run(boom, "flaky job")


def test_queue_enqueue_drain_persists():
    run(queue_handler, "enqueue a")
    run(queue_handler, "enqueue b")
    assert run(queue_handler, "drain") == "drained 2: a; b"
    assert run(queue_handler, "drain") == "drained 0: "
