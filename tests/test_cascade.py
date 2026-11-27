"""PLANNER=cascade: Laya decides when sure, OpenAI when Laya is under the floor; either one covers for the other being down."""
import pytest
from src.orchestrator.planner import CascadePlanner, PlannerUnavailable
from src.orchestrator.planner.base import Planner, last_decision

TYPES = {"route_call": "route a phone call", "funds": "move money"}


class Fake(Planner):
    def __init__(self, answer, confidence=None, down=False):
        self.answer, self.confidence, self.down, self.calls = answer, confidence, down, 0

    async def plan(self, text, agent_types, examples=None):
        self.calls += 1
        if self.down:
            raise PlannerUnavailable("down")
        last_decision.set({"choice": self.answer[0] if self.answer else "none", "confidence": self.confidence, "model": "m"})
        return self.answer


async def test_sure_laya_decides_and_openai_is_not_asked():
    laya, oai = Fake(["funds"], 0.9), Fake(["route_call"])
    assert await CascadePlanner(laya, oai, 0.8).plan("x", TYPES) == ["funds"]
    assert oai.calls == 0 and last_decision.get()["decided_by"] == "laya"


async def test_a_sure_none_from_laya_is_still_checked_by_openai():
    laya, oai = Fake([], 0.99), Fake(["route_call"])
    assert await CascadePlanner(laya, oai, 0.8).plan("roll a d20", TYPES) == ["route_call"] and oai.calls == 1
    assert last_decision.get()["escalated"] == "laya said none"
    laya, oai = Fake([], 0.99), Fake([])
    assert await CascadePlanner(laya, oai, 0.8).plan("hello", TYPES) == []  # both agree: no route


@pytest.mark.parametrize("laya_answer", [["funds"], []])
async def test_unsure_laya_goes_to_openai_and_openai_wins(laya_answer):
    laya, oai = Fake(laya_answer, 0.44), Fake(["route_call"])
    assert await CascadePlanner(laya, oai, 0.8).plan("phone call about overbilling", TYPES) == ["route_call"]
    d = last_decision.get()
    assert d["decided_by"] == "openai" and d["laya"]["confidence"] == 0.44 and d["backup"]["choice"] == "route_call"


async def test_openai_down_keeps_layas_unsure_answer():
    assert await CascadePlanner(Fake(["funds"], 0.3), Fake([], down=True), 0.8).plan("x", TYPES) == ["funds"]
    assert last_decision.get()["decided_by"] == "laya" and "error" in last_decision.get()["backup"]


async def test_laya_down_openai_decides():
    assert await CascadePlanner(Fake([], down=True), Fake(["funds"]), 0.8).plan("x", TYPES) == ["funds"]
    assert last_decision.get()["decided_by"] == "openai"


async def test_both_down_is_unavailable_so_the_request_parks():
    with pytest.raises(PlannerUnavailable):
        await CascadePlanner(Fake([], down=True), Fake([], down=True), 0.8).plan("x", TYPES)
