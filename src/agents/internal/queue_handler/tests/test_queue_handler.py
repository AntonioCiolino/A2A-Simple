"""queue_handler: durable FIFO in queue_items. Unit tests, then the A2A contract (a duplicate enqueue stores once)."""
import pytest
from src.agents import Rejected
from src.agents.internal import queue_handler
from src.agents.testkit import check_contract, run
from src.store import db


def test_enqueue_then_drain_in_order_and_empty_after():
    for item in ("a", "b", "c"):
        assert run(queue_handler, f"enqueue {item}") == f"enqueued: {item}"
    assert run(queue_handler, "drain") == "drained 3: a; b; c"
    assert run(queue_handler, "drain") == "drained 0: "


@pytest.mark.parametrize("text", ["queue: buy tickets", "please hold buy tickets", "ENQUEUE buy tickets"])
def test_enqueue_phrasings(text):
    assert run(queue_handler, text) == "enqueued: buy tickets"


def test_items_survive_a_new_connection(db_path):
    run(queue_handler, "enqueue kept")
    assert db.connect(db_path).execute("SELECT payload FROM queue_items WHERE state='pending'").fetchone()[0] == "kept"


def test_other_requests_are_rejected():
    with pytest.raises(Rejected):
        run(queue_handler, "what time is it")


async def test_a2a_contract_and_no_double_enqueue(db_path):
    await check_contract(queue_handler, db_path, "enqueue once")
    assert db.connect(db_path).execute("SELECT count(*) FROM queue_items").fetchone()[0] == 1
