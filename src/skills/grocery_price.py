"""Mock grocery price lookup from a fake price table."""
from src.skills import SkillError

NAME = "grocery_price"
DESCRIPTION = "Look up the price of a grocery item, e.g. 'price of milk'."
KEYWORDS = ["grocery", "price", "milk", "bread", "eggs", "apple", "cost"]
PRICES = {"milk": 1.20, "bread": 2.50, "eggs": 3.10, "apple": 0.50, "cheese": 4.75}


async def run(input: str) -> str:
    text = input.lower()
    for item, price in PRICES.items():
        if item in text:
            return f"{item} costs ${price:.2f}"
    raise SkillError(f"no price for '{input}'. Known items: {', '.join(PRICES)}", retryable=False)
