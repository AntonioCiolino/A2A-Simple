"""email_router: picks a team mailbox from the request and an optional from/to/body envelope; notifies on macOS."""
import asyncio
import pytest
from src.agents import NeedsInput, all_agent_types, external_agent_types, home
from src.agents.internal import email_router as pkg
from src.agents.internal.email_router import agent as email_router
from src.agents.testkit import check_contract, run, serve
from src.a2a_layer.client import send_task


@pytest.fixture(autouse=True)
def no_popups(monkeypatch):
    monkeypatch.setenv("EMAIL_NOTIFY", "0")


def test_is_a_core_agent_the_factory_starts_at_boot():
    assert pkg in all_agent_types() and home(pkg) == "internal" and pkg.AUTOSTART is True
    assert pkg not in external_agent_types()


def test_team_named_in_request_without_envelope():
    assert run(email_router, "send an email to sales") == "email routed to sales (sales@example.com)"


@pytest.mark.parametrize("text,team", [("my invoice is wrong", "billing"), ("the app shows an error", "support"),
                                       ("can I get a quote", "sales"), ("please review this contract", "legal"),
                                       ("question about payroll", "hr")])
def test_keywords_route_when_no_team_named(text, team):
    assert run(email_router, f"route this email: {text}").startswith(f"email routed to {team}")


def test_json_envelope_is_used_and_echoed():
    out = run(email_router, 'route this email {"from": "Jo <jo@x.com>", "to": "legal@acme.com"}')
    assert out == "email routed to legal (legal@example.com) [from: jo@x.com; to: legal@acme.com]"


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


def test_notification_text_is_passed_as_arguments_not_script(monkeypatch):
    seen = {}

    class P:
        async def wait(self):
            return 0

    async def fake(*args, **kw):
        seen["args"] = args
        return P()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    monkeypatch.setenv("EMAIL_NOTIFY", "1")
    out = run(email_router, 'email to sales {"from": "a@x.com", "body": "he said \\" & do shell script"}')
    assert out.endswith("(notification sent)")
    assert seen["args"][0] == "osascript"
    assert seen["args"][-2:] == ('he said " & do shell script', "Email to sales from a@x.com")


def test_notification_failure_does_not_fail_the_routing(monkeypatch):
    async def missing(*args, **kw):
        raise FileNotFoundError("osascript")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", missing)
    monkeypatch.setenv("EMAIL_NOTIFY", "1")
    assert run(email_router, "email to sales").endswith("(notification failed)")


async def test_a2a_contract(db_path):
    r = await check_contract(email_router, db_path, 'email to billing {"from": "a@x.com"}')
    assert r["text"] == "email routed to billing (billing@example.com) [from: a@x.com; to: -]"


async def test_a2a_question_then_answer(db_path):
    async with serve(email_router, db_path) as url:
        q = await send_task(url, "m1", "route this email please")
        assert q["status"] == "input_required"
        a = await send_task(url, "m2", "legal", task_id=q["task_id"], context_id=q["context_id"])
    assert a["status"] == "completed" and a["text"].startswith("email routed to legal")
