"""route_call: mock call routing. Unit tests, then the A2A contract including the input_required follow-up."""
import pytest
from src.agents import NeedsInput
from src.agents.internal.route_call import agent as route_call  # the module, to reach its tables and helpers
from src.agents.testkit import check_contract, run, serve
from src.a2a_layer.client import send_task


@pytest.mark.parametrize("dest", list(route_call.DESTINATIONS))
def test_each_destination(dest):
    assert run(route_call, f"route call to {dest.upper()}") == f"call routed to {dest} ({route_call.DESTINATIONS[dest]})"


def test_no_destination_asks_which():
    with pytest.raises(NeedsInput, match="sales, support, billing"):
        run(route_call, "call my mother")


async def test_a2a_contract(db_path):
    assert (await check_contract(route_call, db_path, "route call to sales"))["text"].startswith("call routed to sales")


async def test_a2a_question_then_answer_completes_the_same_task(db_path):
    async with serve(route_call, db_path) as url:
        q = await send_task(url, "m1", "route my call")
        assert q["status"] == "input_required"
        a = await send_task(url, "m2", "billing", task_id=q["task_id"], context_id=q["context_id"])
        assert a["status"] == "completed" and a["text"].startswith("call routed to billing") and a["task_id"] == q["task_id"]


async def test_a2a_unhelpful_answer_is_declined_not_asked_forever(db_path):
    async with serve(route_call, db_path) as url:
        q = await send_task(url, "m1", "route my call")
        a = await send_task(url, "m2", "my mother", task_id=q["task_id"], context_id=q["context_id"])
    assert a["status"] == "rejected"
