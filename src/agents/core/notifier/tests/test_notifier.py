"""notifier: desktop notifications, called by other agents over A2A. Unit tests, then the A2A contract."""
import asyncio
import json
import pytest
from src.agents import AgentError, Rejected, core_agent_types, external_agent_types, home
from src.agents.core import notifier as pkg
from src.agents.core.notifier import agent as notifier
from src.agents.testkit import check_contract, run


@pytest.fixture(autouse=True)
def no_popups(monkeypatch):
    monkeypatch.setenv("NOTIFY_DESKTOP", "0")


def test_is_a_core_agent_started_at_boot_with_the_notify_tag():
    assert pkg in core_agent_types() and home(pkg) == "core" and pkg.TAGS == ["notify"]
    assert pkg not in external_agent_types()


@pytest.mark.parametrize("text,title,body", [
    ('{"title": "Email to sales", "body": "2d6: [3, 4] = 7"}', "Email to sales", "2d6: [3, 4] = 7"),
    ('{"body": "only a body"}', "A2A demo", "only a body"),
    ("notify me that the build finished", "A2A demo", "the build finished"),
    ("pop up a reminder saying stand up", "A2A demo", "reminder saying stand up"),
    ("lunch is ready", "A2A demo", "lunch is ready"),
])
def test_parse_title_and_body(text, title, body):
    assert notifier.parse(text) == (title, body)


def test_long_texts_are_capped():
    title, body = notifier.parse(json.dumps({"title": "t" * 500, "body": "b" * 5000}))
    assert len(title) == notifier.MAX_TITLE and len(body) == notifier.MAX_BODY


def test_empty_message_is_rejected():
    with pytest.raises(Rejected):
        run(notifier, '{"title": "nothing to say"}')


def test_disabled_skips_but_completes():
    assert run(notifier, "notify me that tests pass") == "notification skipped (desktop notifications off): A2A demo: tests pass"


def test_text_goes_to_osascript_as_arguments_not_script(monkeypatch):
    seen = {}

    class P:
        async def wait(self):
            return 0

    async def fake(*args, **kw):
        seen["args"] = args
        return P()
    monkeypatch.setattr(asyncio, "create_subprocess_exec", fake)
    monkeypatch.setenv("NOTIFY_DESKTOP", "1")
    out = run(notifier, json.dumps({"title": "Email to sales", "body": 'he said " & do shell script "rm"'}))
    assert out == 'notification shown: Email to sales: he said " & do shell script "rm"'
    assert seen["args"][0] == "osascript" and seen["args"][-2:] == ('he said " & do shell script "rm"', "Email to sales")


def test_osascript_failure_is_a_fatal_error(monkeypatch):
    async def missing(*args, **kw):
        raise FileNotFoundError("osascript")
    monkeypatch.setattr(asyncio, "create_subprocess_exec", missing)
    monkeypatch.setenv("NOTIFY_DESKTOP", "1")
    with pytest.raises(AgentError) as e:
        run(notifier, "notify me")
    assert e.value.retryable is False


async def test_a2a_contract(db_path):
    r = await check_contract(notifier, db_path, '{"title": "Email to hr", "body": "hello"}')
    assert r["text"] == "notification skipped (desktop notifications off): Email to hr: hello"
