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


async def test_change_notifies_the_notifier_over_a2a(db_path):
    """Agent to agent: funds -> notifier, a real A2A call between two processes, with the change in the body."""
    import json
    from src.agents.core.notifier import agent as notifier
    async with serve(notifier, db_path) as note, serve(funds, db_path, {"NOTIFIER_URL": note}) as url:
        assert (await send_task(url, "n1", "add 50 to frank"))["text"] == "frank balance is 50.00"
        assert (await send_task(url, "n2", "remove 20 from frank"))["text"] == "frank balance is 30.00"
    calls = [json.loads(e["body"]) for e in db.list_events(db.connect(db_path), 0) if e["kind"] == "a2a"]
    notes = [c for c in calls if c["agent"] == "notifier" and c["phase"] == "start"]
    assert [c["caller"] for c in notes] == ["funds", "funds"]
    assert [json.loads(c["text"])["body"] for c in notes] == ["50.00 added to frank; balance is 50.00",
                                                             "20.00 removed from frank; balance is 30.00"]


def test_change_survives_an_unreachable_notifier(monkeypatch):
    """Negative: the notifier is down. The change is still applied and the reply is unchanged."""
    monkeypatch.setenv("NOTIFIER_URL", "http://127.0.0.1:9")
    assert run(funds, "add 5 to gina") == "gina balance is 5.00"
    assert run(funds, "remove 2 from gina") == "gina balance is 3.00"


def test_only_a_real_change_is_announced(monkeypatch):
    """Negative: an overdraft or a rejected request changes nothing, so nothing is announced."""
    import json
    from src.agents.internal.funds import agent
    sent = []

    async def fake_call(caller, tag, text, override_env=None):
        sent.append((caller, tag, json.loads(text)))
        return {"status": "completed", "text": "ok"}
    monkeypatch.setattr(agent.peers, "call", fake_call)
    with pytest.raises(AgentError):
        run(funds, "remove 100 from hank")
    with pytest.raises(Rejected):
        run(funds, "open an account")
    assert sent == []
    run(funds, "add 4 to hank")
    assert sent == [("funds", "notify", {"title": "Funds changed", "body": "4.00 added to hank; balance is 4.00"})]


async def test_duplicate_delivery_notifies_once(db_path):
    """Negative: the same message id delivered twice moves the money once and announces it once."""
    import json
    from src.agents.core.notifier import agent as notifier
    async with serve(notifier, db_path) as note, serve(funds, db_path, {"NOTIFIER_URL": note}) as url:
        for _ in range(2):
            assert (await send_task(url, "dup", "add 9 to ivy"))["text"] == "ivy balance is 9.00"
    calls = [json.loads(e["body"]) for e in db.list_events(db.connect(db_path), 0) if e["kind"] == "a2a"]
    assert len([c for c in calls if c["agent"] == "notifier" and c["phase"] == "start"]) == 1


def test_check_balance_reads_without_changing(monkeypatch):
    """check account: several phrasings, the balance is reported and unchanged, and nothing is announced."""
    from src.agents.internal.funds import agent
    run(funds, "add 40 to jill")
    sent = []

    async def fake_call(*a, **k):
        sent.append(a)
        return {"status": "completed", "text": "ok"}
    monkeypatch.setattr(agent.peers, "call", fake_call)
    for q in ["check jill's balance", "what is the balance of jill", "check account jill", "how much is in jill's account"]:
        assert run(funds, q) == "jill balance is 40.00", q
    assert sent == []
    assert run(funds, "add 0 to jill") == "jill balance is 40.00"


def test_check_unknown_account_is_an_answer_not_an_error():
    """Negative: checking an account that does not exist creates nothing and says so."""
    assert run(funds, "check kim's balance") == "no account named 'kim'"
    assert run(funds, "check kim's balance") == "no account named 'kim'"


def test_check_without_a_name_uses_the_default_account():
    assert run(funds, "check balance") == "no account named 'default'"
    run(funds, "add 3")
    assert run(funds, "check balance") == "default balance is 3.00"


def test_open_an_account_is_still_rejected():
    """Negative: a question with no amount that is not a balance check stays a polite rejection."""
    with pytest.raises(Rejected):
        run(funds, "how do I open a bank account")


def test_check_finds_the_name_in_any_common_phrasing():
    """The account is the name in the request, never 'default', however it is written."""
    run(funds, "add 25 to tom")
    for q in ["check toms account", "check tom's account", "check tom\u2019s account", "check tom", "tom balance",
              "toms balance", "balance for tom", "account of tom", "check the account for tom please",
              "how much money does tom have", "CHECK TOMS ACCOUNT"]:
        assert run(funds, q) == "tom balance is 25.00", q


def test_check_does_not_strip_an_s_that_belongs_to_the_name():
    """Negative: 'toms' is only read as 'tom' when no account named 'toms' exists."""
    run(funds, "add 1 to tom")
    run(funds, "add 2 to toms")
    assert run(funds, "check toms account") == "toms balance is 2.00"
    assert run(funds, "check tom's account") == "tom balance is 1.00"


def test_check_of_an_unknown_name_names_it_and_never_falls_back_to_default():
    """Negative: an unknown name is reported as that name, even when a 'default' account exists."""
    run(funds, "add 3")
    assert run(funds, "check zoes account") == "no account named 'zoes'"
    assert run(funds, "check balance") == "default balance is 3.00"

