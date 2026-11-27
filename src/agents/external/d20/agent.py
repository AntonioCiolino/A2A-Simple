"""Dice roller: 'roll a d20', 'roll 2d6+3', 'roll a d20 with advantage'. External-only: runs as its own process."""
import json
import os
import random
import re
import uuid
import httpx
from src import config
from src.a2a_layer.client import send
from src.agents import AgentError

NAME = "d20"
DESCRIPTION = "Roll dice for a game, e.g. 'roll a d20', 'roll 2d6+3' or 'roll with advantage'. Can email the result: 'roll 2d6+3 and email it to sales'."
EXAMPLES = ['roll a d20', 'roll 2d6+3', 'roll a d20 with advantage', 'roll for initiative', 'give me a d8', 'roll 4d6 for stats', 'roll a d20 and email it to sales']  # sample requests; published in the Agent Card for routing
DICE = re.compile(r"(\d*)\s*d\s*(\d+)\s*(?:([+-])\s*(\d+))?")
MAX_DICE, MAX_SIDES = 100, 1000
_rng = random.SystemRandom()


def roll(count: int, sides: int, rng=_rng) -> list[int]:
    return [rng.randint(1, sides) for _ in range(count)]


PEER_TAG = "email"  # the capability this agent looks for (agent to agent): any agent whose card has this tag


async def find_peer(core_url: str | None = None) -> str | None:
    """URL of a live agent with the email capability. EMAIL_ROUTER_URL wins; otherwise ask the core's registry
    (GET /registry?tag=email), which returns Agent Cards, and use the first card's interface URL."""
    if os.getenv("EMAIL_ROUTER_URL"):
        return os.environ["EMAIL_ROUTER_URL"]
    try:
        async with httpx.AsyncClient(timeout=2) as http:
            cards = (await http.get((core_url or config.CORE_URL) + "/registry", params={"tag": PEER_TAG})).json()["agents"]
        return cards[0]["supportedInterfaces"][0]["url"] if cards else None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None


EMAIL_WORD = re.compile(r"\be-?mail\b|\bmail\b")
TEAM = re.compile(r"\bto\s+(\w+)")


async def email_roll(request: str, result: str) -> str:
    """Agent to agent: ask the email_router agent (A2A) to deliver the roll. Never loses the roll: problems become a note."""
    team = TEAM.search(request[EMAIL_WORD.search(request).end():].lower())
    note = {"from": "d20", "body": result}
    url = await find_peer()
    if url is None:
        return f"{result}\nemail not sent (unreachable): no live agent with the {PEER_TAG!r} tag in the core registry"
    status, reply, _ = await send(url, uuid.uuid4().hex, f"email to {team.group(1) if team else 'someone'} {json.dumps(note)}")
    return f"{result}\nemail: {reply}" if status == "completed" else f"{result}\nemail not sent ({status}): {reply}"


async def run(input: str) -> str:
    wants_email = EMAIL_WORD.search(input.lower())
    result = await roll_text(EMAIL_WORD.split(input.lower(), 1)[0] if wants_email else input.lower())
    return await email_roll(input, result) if wants_email else result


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
