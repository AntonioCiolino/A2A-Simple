"""funds: balances in the funds table. Unit tests, then the A2A contract (a duplicate delivery must not pay twice)."""
import pytest
from src.agents import AgentError, Rejected
from src.agents.internal import funds
from src.agents.testkit import check_contract, run, serve
from src.a2a_layer.client import send_task
from src.store import db


def test_add_and_remove():
    assert run(funds, "add 50 to alice") == "alice balance is 50.00"
    assert run(funds, "remove 20 from alice") == "alice balance is 30.00"
    assert run(funds, "withdraw 0.5 from alice") == "alice balance is 29.50"


def test_overdraft_is_fatal_and_leaves_the_balance():
    run(funds, "add 10 to bob")
    with pytest.raises(AgentError) as e:
        run(funds, "remove 100 from bob")
    assert e.value.retryable is False and "insufficient funds" in str(e.value)
    assert run(funds, "add 0 to bob") == "bob balance is 10.00"


def test_accounts_are_separate_and_default_exists():
    run(funds, "add 5 to carol")
    assert run(funds, "add 7") == "default balance is 7.00"
    assert run(funds, "add 0 to carol") == "carol balance is 5.00"


def test_no_amount_is_rejected_not_failed():
    with pytest.raises(Rejected):
        run(funds, "how do I open a bank account")


def test_balance_is_durable(db_path):
    run(funds, "add 12 to dave")
    row = db.connect(db_path).execute("SELECT balance FROM funds WHERE account='dave'").fetchone()
    assert row["balance"] == 12


async def test_a2a_contract_and_no_double_credit(db_path):
    r = await check_contract(funds, db_path, "add 50 to erin")  # sends the same message id twice
    assert r["text"] == "erin balance is 50.00"
    assert db.connect(db_path).execute("SELECT balance FROM funds WHERE account='erin'").fetchone()["balance"] == 50


async def test_a2a_rejected_and_failed(db_path):
    async with serve(funds, db_path) as url:
        assert (await send_task(url, "m1", "open an account"))["status"] == "rejected"
        r = await send_task(url, "m2", "remove 5 from nobody")
    assert r["status"] == "failed" and r["retryable"] is False
