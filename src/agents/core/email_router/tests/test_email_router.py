"""email_router: picks a team mailbox from the request and an optional from/to/body envelope; notifies on macOS."""
import json
import pytest
from src.agents import NeedsInput, core_agent_types, external_agent_types, home
from src.agents.core import email_router as pkg
from src.agents.core.email_router import agent as email_router
from src.agents.testkit import check_contract, run, serve
from src.a2a_layer.client import send_task


@pytest.fixture(autouse=True)
def no_notifier(monkeypatch):
    """Unit tests need no notifier: point the lookup at nothing, so routing answers with a 'not sent' note."""
    monkeypatch.setenv("NOTIFIER_URL", "http://127.0.0.1:9")


def test_is_a_core_agent_the_factory_starts_at_boot():
    assert pkg in core_agent_types() and home(pkg) == "core"
    assert pkg not in external_agent_types()


def test_team_named_in_request_without_envelope():
    assert run(email_router, "send an email to sales").startswith("email routed to sales (sales@example.com) (notification not sent")


@pytest.mark.parametrize("text,team", [("my invoice is wrong", "billing"), ("the app shows an error", "support"),
                                       ("can I get a quote", "sales"), ("please review this contract", "legal"),
                                       ("question about payroll", "hr")])
def test_keywords_route_when_no_team_named(text, team):
    assert run(email_router, f"route this email: {text}").startswith(f"email routed to {team}")


def test_json_envelope_is_used_and_echoed():
    out = run(email_router, 'route this email {"from": "Jo <jo@x.com>", "to": "legal@acme.com"}')
    assert out.startswith("email routed to legal (legal@example.com) [from: jo@x.com; to: legal@acme.com] (notification")


def test_line_envelope_to_address_picks_team():
    assert "support" in run(email_router, "where does this go?\nfrom: a@x.com\nto: support-eu@acme.com")


def test_named_team_beats_to_address():
    assert "hr" in run(email_router, 'forward this to hr {"to": "sales@acme.com"}')


def test_partial_envelope_and_bad_json_are_tolerated():
    assert "[from: a@x.com; to: -]" in run(email_router, 'email to sales {"from": "a@x.com"}')
    assert run(email_router, "email to sales {not json}").startswith("email routed to sales")
    assert run(email_router, 'email to sales ["a", "list"]').startswith("email routed to sales")


def test_parse_splits_text_and_envelope():
    text, env = email_router.parse('hi {"from": "a@x.com", "to": "b@y.com", "body": "yo", "cc": "ignored"}')
    assert text == "hi" and env == {"from": "a@x.com", "to": "b@y.com", "body": "yo"}


def test_no_team_asks_which():
    with pytest.raises(NeedsInput, match="sales, support, billing, legal, hr"):
        run(email_router, 'route this email {"from": "a@x.com"}')


def test_routing_without_a_notifier_still_answers():
    """The notifier is unreachable (see the no_notifier fixture): the email is still routed, with a note."""
    out = run(email_router, "email to sales")
    assert out.startswith("email routed to sales (sales@example.com) (notification not sent: unreachable")


async def test_calls_the_notifier_over_a2a(db_path):
    """Agent to agent: email_router -> notifier, a real A2A call between two processes."""
    from src.agents.core.notifier import agent as notifier
    async with serve(notifier, db_path) as note, serve(email_router, db_path, {"NOTIFIER_URL": note}) as mail:
        r = await send_task(mail, "m1", 'email to legal {"from": "jo@x.com", "body": "contract attached"}')
    assert r["status"] == "completed"
    assert r["text"] == "email routed to legal (legal@example.com) [from: jo@x.com; to: -] (notified)"
    from src.store import db
    calls = [json.loads(e["body"]) for e in db.list_events(db.connect(db_path), 0) if e["kind"] == "a2a"]
    assert [(c["caller"], c["agent"], c["phase"]) for c in calls if c["agent"] == "notifier"] == \
           [("email_router", "notifier", "start"), ("email_router", "notifier", "finish")]
    assert json.loads(next(c for c in calls if c["agent"] == "notifier")["text"]) == {"title": "Email to legal from jo@x.com", "body": "contract attached"}


async def test_a2a_contract(db_path):
    r = await check_contract(email_router, db_path, 'email to billing {"from": "a@x.com"}')
    assert r["text"].startswith("email routed to billing (billing@example.com) [from: a@x.com; to: -] (notification not sent")


async def test_a2a_question_then_answer(db_path):
    async with serve(email_router, db_path) as url:
        q = await send_task(url, "m1", "route this email please")
        assert q["status"] == "input_required"
        a = await send_task(url, "m2", "legal", task_id=q["task_id"], context_id=q["context_id"])
    assert a["status"] == "completed" and a["text"].startswith("email routed to legal")
