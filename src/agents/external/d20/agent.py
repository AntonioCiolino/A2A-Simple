"""Dice roller: 'roll a d20', 'roll 2d6+3', 'roll a d20 with advantage'. External-only: runs as its own process."""
import json
import random
import re
from src.agents import AgentError, peers

NAME = "d20"
DESCRIPTION = "Roll dice for a game, e.g. 'roll a d20', 'roll 2d6+3' or 'roll with advantage'. Announces each roll as a desktop notification; can email it: 'roll 2d6+3 and email it to sales'."
EXAMPLES = ['roll a d20', 'roll 2d6+3', 'roll a d20 with advantage', 'roll for initiative', 'give me a d8', 'roll 4d6 for stats', 'roll a d20 and email it to sales']  # sample requests; published in the Agent Card for routing
DICE = re.compile(r"(\d*)\s*d\s*(\d+)\s*(?:([+-])\s*(\d+))?")
MAX_DICE, MAX_SIDES = 100, 1000
_rng = random.SystemRandom()


def roll(count: int, sides: int, rng=_rng) -> list[int]:
    return [rng.randint(1, sides) for _ in range(count)]


PEER_TAG = "email"  # the capability this agent looks for (agent to agent): any agent whose card has this tag


async def find_peer(core_url: str | None = None) -> str | None:
    """URL of a live agent with the email capability (EMAIL_ROUTER_URL wins; else GET /registry?tag=email)."""
    return await peers.find(PEER_TAG, "EMAIL_ROUTER_URL", core_url)


EMAIL_WORD = re.compile(r"\be-?mail\b|\bmail\b")
TEAM = re.compile(r"\bto\s+(\w+)")


async def email_roll(request: str, result: str) -> str:
    """Agent to agent: ask the email_router agent (A2A) to deliver the roll. Never loses the roll: problems become a note."""
    team = TEAM.search(request[EMAIL_WORD.search(request).end():].lower())
    note = {"from": "d20", "body": result}
    r = await peers.call(NAME, PEER_TAG, f"email to {team.group(1) if team else 'someone'} {json.dumps(note)}", "EMAIL_ROUTER_URL")
    return f"{result}\nemail: {r['text']}" if r["status"] == "completed" else f"{result}\nemail not sent ({r['status']}): {r['text']}"


async def notify_roll(result: str) -> str:
    """Agent to agent: ask the notifier (tag "notify", or NOTIFIER_URL) to show the roll. Never loses the roll."""
    r = await peers.call(NAME, "notify", json.dumps({"title": "d20 roll", "body": result}), "NOTIFIER_URL")
    return f"{result}\nnotified" if r["status"] == "completed" else f"{result}\nnotification not sent ({r['status']}): {r['text']}"


async def run(input: str) -> str:
    wants_email = EMAIL_WORD.search(input.lower())
    result = await roll_text(EMAIL_WORD.split(input.lower(), 1)[0] if wants_email else input.lower())
    # emailed rolls are announced by email_router (one notification per roll); plain rolls are announced here
    return await email_roll(input, result) if wants_email else await notify_roll(result)


async def roll_text(text: str) -> str:
    m = DICE.search(text)
    count, sides = (int(m.group(1) or 1), int(m.group(2))) if m else (1, 20)  # no dice named: a d20
    bonus = (int(m.group(4)) * (1 if m.group(3) == "+" else -1)) if m and m.group(4) else 0
    if not (1 <= count <= MAX_DICE and 2 <= sides <= MAX_SIDES):
        raise AgentError(f"cannot roll {count}d{sides}: up to {MAX_DICE} dice with 2-{MAX_SIDES} sides", retryable=False)
    mode = "advantage" if "advantage" in text and "disadvantage" not in text else "disadvantage" if "disadvantage" in text else None
    if mode and count == 1:  # two rolls, keep the higher (advantage) or the lower (disadvantage)
        pair = roll(2, sides)
        kept = max(pair) if mode == "advantage" else min(pair)
        return f"1d{sides} with {mode}: {pair} -> {kept}{f' {bonus:+d}' if bonus else ''} = {kept + bonus}"
    rolls = roll(count, sides)
    spec = f"{count}d{sides}{f'{bonus:+d}' if bonus else ''}"
    return f"{spec}: {rolls}{f' {bonus:+d}' if bonus else ''} = {sum(rolls) + bonus}"
