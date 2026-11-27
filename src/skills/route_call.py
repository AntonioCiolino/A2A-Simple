"""Mock call routing: pretend to connect a call to a destination."""
from src.skills import SkillError

NAME = "route_call"
DESCRIPTION = "Route a phone call to a destination, e.g. 'route call to sales'."
KEYWORDS = ["route", "call", "phone", "dial", "transfer"]
DESTINATIONS = {"sales": "+1-555-0100", "support": "+1-555-0101", "billing": "+1-555-0102"}


async def run(input: str) -> str:
    text = input.lower()
    for name, number in DESTINATIONS.items():
        if name in text:
            return f"call routed to {name} ({number})"
    raise SkillError(f"unknown destination in '{input}'. Known: {', '.join(DESTINATIONS)}", retryable=False)
