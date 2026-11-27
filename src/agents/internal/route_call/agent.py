"""Mock call routing: pretend to connect a call to a destination."""
from src.agents import NeedsInput

NAME = "route_call"
DESCRIPTION = "Route a phone call to a destination, e.g. 'route call to sales'."
EXAMPLES = ['route call to sales', 'connect me to support', 'transfer this call to billing', 'forward the phone call to sales', 'put me through to the support team', 'patch the call through to billing']  # sample requests; published in the Agent Card for routing
DESTINATIONS = {"sales": "+1-555-0100", "support": "+1-555-0101", "billing": "+1-555-0102"}


async def run(input: str) -> str:
    text = input.lower()
    for name, number in DESTINATIONS.items():
        if name in text:
            return f"call routed to {name} ({number})"
    # no destination: ask for one (input_required); a second answer without one is declined by the server
    raise NeedsInput(f"Which destination should I route the call to: {', '.join(DESTINATIONS)}?")
