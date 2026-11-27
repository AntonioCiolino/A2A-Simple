"""Mock grocery price lookup from a fake price table."""
from src.agents import Rejected

NAME = "grocery_price"
DESCRIPTION = "Look up the price of a grocery item, e.g. 'price of milk'."
EXAMPLES = ['price of milk', 'how much does a litre of milk cost', 'what does cheese cost', 'how much are eggs', 'tell me the price of an apple', 'what does a bag of apples cost']  # sample requests; published in the Agent Card for routing
PRICES = {"milk": 1.20, "bread": 2.50, "eggs": 3.10, "apple": 0.50, "cheese": 4.75}


async def run(input: str) -> str:
    text = input.lower()
    for item, price in PRICES.items():
        if item in text:
            return f"{item} costs ${price:.2f}"
    raise Rejected(f"I only know grocery prices for {', '.join(PRICES)}; I can't help with '{input}'.")
