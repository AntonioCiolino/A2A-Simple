"""Email router: decide which team mailbox an email goes to. Core (internal): the factory starts it at boot (AUTOSTART).
Input is the request text, optionally with the message's envelope (from, to, body) as a JSON object or as `from:` / `to:` lines.
Each routed email also pops a real macOS notification (see notify_enabled):
  'route this email: my invoice is wrong {"from": "a@x.com", "to": "help@acme.com"}'
  'send an email to sales\nfrom: a@x.com'"""
import asyncio
import json
import re
import sys
from src.agents import NeedsInput

NAME = "email_router"
TAGS = ["email"]  # capability tag in the Agent Card: other agents find this one with GET /registry?tag=email
AUTOSTART = True  # a core service: the factory starts one at boot so other agents (d20) can always reach it
DESCRIPTION = "Route an email to the right team mailbox (sales, support, billing, legal, hr), optionally given its from/to addresses."
EXAMPLES = ['route this email to the right team', 'send an email to sales', 'who should get this email about my invoice', 'forward the email from jo@x.com to support', 'which inbox does this complaint email go to', 'route an email to legal']  # sample requests; published in the Agent Card for routing
MAILBOXES = {"sales": "sales@example.com", "support": "support@example.com", "billing": "billing@example.com",
             "legal": "legal@example.com", "hr": "hr@example.com"}
KEYWORDS = {  # team -> words that point at it (checked after an explicit team name)
    "billing": ("invoice", "refund", "charge", "payment", "receipt"),
    "support": ("broken", "error", "bug", "help", "outage", "password", "complaint"),
    "sales": ("quote", "pricing", "demo", "purchase", "buy"),
    "legal": ("contract", "lawsuit", "nda", "gdpr", "subpoena"),
    "hr": ("payroll", "vacation", "hiring", "resume", "benefits"),
}
def notify_enabled() -> bool:
    """A real macOS notification per routed email. Off elsewhere and under pytest; EMAIL_NOTIFY=0|1 overrides."""
    import os
    return os.getenv("EMAIL_NOTIFY", "1" if sys.platform == "darwin" and "pytest" not in sys.modules else "0") == "1"


async def notify(title: str, body: str) -> bool:
    """Show a macOS notification. osascript gets the text as arguments (never spliced into the script)."""
    script = ["-e", "on run argv", "-e", "display notification (item 1 of argv) with title (item 2 of argv)", "-e", "end run"]
    try:
        proc = await asyncio.create_subprocess_exec("osascript", *script, body, title,
                                                    stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        return await asyncio.wait_for(proc.wait(), 5) == 0
    except (OSError, asyncio.TimeoutError):
        return False


ADDR = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
ENVELOPE = re.compile(r"\{.*\}", re.S)
LINE = re.compile(r"^\s*(from|to)\s*:\s*(.+?)\s*$", re.I | re.M)


def parse(input: str) -> tuple[str, dict]:
    """Split the request into (text, envelope). The envelope is optional: {'from': ..., 'to': ...}, each optional."""
    env: dict = {}
    text = input
    m = ENVELOPE.search(text)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict):
                env = {k: str(data[k]) for k in ("from", "to", "body") if data.get(k)}
                text = text.replace(m.group(0), " ")
        except ValueError:
            pass  # not an envelope: leave it in the text
    for key, value in LINE.findall(text):
        env.setdefault(key.lower(), value)
    text = LINE.sub(" ", text)
    return text.strip(), env


def pick_team(text: str, env: dict) -> str | None:
    """Explicit team name in the request wins, then the `to` address, then keywords."""
    words = set(re.findall(r"[a-z]+", text.lower()))
    for team in MAILBOXES:
        if team in words:
            return team
    for team in MAILBOXES:  # to: sales@acme.com / billing-eu@acme.com
        if re.match(rf"{team}\b", env.get("to", "").lower().lstrip("<\"' ")):
            return team
    for team, keys in KEYWORDS.items():
        if words & set(keys):
            return team
    return None


async def run(input: str) -> str:
    text, env = parse(input)
    team = pick_team(text, env)
    if team is None:  # nothing to go on: ask (input_required); a second answer without a team is declined by the server
        raise NeedsInput(f"Which team should this email go to: {', '.join(MAILBOXES)}?")
    sender = ADDR.search(env.get("from", ""))
    out = f"email routed to {team} ({MAILBOXES[team]})"
    if env.get("from") or env.get("to"):
        out += f" [from: {sender.group(0) if sender else env.get('from', '-')}; to: {env.get('to', '-')}]"
    if notify_enabled():
        title = f"Email to {team}" + (f" from {sender.group(0) if sender else env['from']}" if env.get("from") else "")
        out += " (notification sent)" if await notify(title, env.get("body") or text) else " (notification failed)"
    return out
