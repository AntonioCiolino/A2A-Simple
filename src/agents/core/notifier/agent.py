"""Notifier: shows a desktop notification (macOS Notification Center). Core service (src/agents/core/): the factory starts it at boot.
Other agents find it by its capability tag ("notify", GET /registry?tag=notify) and call it over A2A, so every
notification is a visible agent-to-agent call. Input: a JSON object {"title": ..., "body": ...} (both optional) or
plain text, which becomes the body:
  '{"title": "Email to sales", "body": "2d6+3: [4, 5] +3 = 12"}'
  'notify me that the build finished'"""
import asyncio
import json
import os
import re
import sys
from src.agents import AgentError, Rejected

NAME = "notifier"
TAGS = ["notify"]  # capability tag in the Agent Card: email_router finds this agent with GET /registry?tag=notify
DESCRIPTION = "Show a desktop notification with a title and a message, e.g. 'notify me that the build finished'."
EXAMPLES = ['notify me that the build finished', 'send me a desktop notification', 'pop up a reminder saying stand up',
            'alert me with the message lunch is ready', 'show a notification titled Deploy with the text done']  # published in the Agent Card for routing
DEFAULT_TITLE = "A2A demo"
MAX_TITLE, MAX_BODY = 100, 500
LEAD = re.compile(r"^\s*(please\s+)?(notify( me)?|alert( me)?|remind( me)?|pop up|show|send( me)?)\b(\s+(a|an|the))?(\s+(desktop\s+)?notification)?(\s+(that|saying|with|of|about))?\s*[:,-]?\s*", re.I)


def enabled() -> bool:
    """Show real notifications? On for macOS outside pytest; NOTIFY_DESKTOP=0|1 overrides (the test kit sets 0)."""
    return os.getenv("NOTIFY_DESKTOP", "1" if sys.platform == "darwin" and "pytest" not in sys.modules else "0") == "1"


def parse(input: str) -> tuple[str, str]:
    """(title, body) from a JSON object or plain text."""
    try:
        data = json.loads(input)
    except ValueError:
        data = None
    if isinstance(data, dict):
        title, body = str(data.get("title") or DEFAULT_TITLE), str(data.get("body") or "")
    else:
        title, body = DEFAULT_TITLE, LEAD.sub("", input).strip() or input.strip()
    return title.strip()[:MAX_TITLE], body.strip()[:MAX_BODY]


async def show(title: str, body: str) -> bool:
    """macOS notification. The texts go to osascript as arguments, never spliced into the script, so quotes or
    AppleScript in them cannot run code."""
    script = ["-e", "on run argv", "-e", "display notification (item 1 of argv) with title (item 2 of argv)", "-e", "end run"]
    try:
        proc = await asyncio.create_subprocess_exec("osascript", *script, body, title,
                                                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        return await asyncio.wait_for(proc.wait(), 5) == 0
    except (OSError, asyncio.TimeoutError):
        return False


async def run(input: str) -> str:
    title, body = parse(input)
    if not body:
        raise Rejected("I show desktop notifications; give me a message, e.g. 'notify me that the build finished'.")
    if not enabled():
        return f"notification skipped (desktop notifications off): {title}: {body}"
    if not await show(title, body):
        raise AgentError("could not show the notification (osascript missing, not macOS, or timed out)", retryable=False)
    return f"notification shown: {title}: {body}"
