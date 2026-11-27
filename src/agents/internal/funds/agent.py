"""Add or remove funds on an account, persisted in the funds table."""
import re

from src.agents import AgentError, Rejected
from src.store.db import connect

NAME = "funds"
DESCRIPTION = "Add or remove funds, e.g. 'add 50 to alice' or 'remove 20 from alice'."
EXAMPLES = ['add 50 to alice', 'remove 20 from alice', "deposit 100 into bob's account", 'withdraw 30 from bob', 'top up carol with 15 dollars', "take 5 dollars out of dave's balance"]  # sample requests; published in the Agent Card for routing


async def run(input: str) -> str:
    text = input.lower()
    amount = re.search(r"(\d+(?:\.\d+)?)", text)
    if not amount:
        raise Rejected(f"I add or remove an amount on an account (e.g. 'add 50 to alice'); I can't help with '{input}'.")
    amount = float(amount.group(1))
    who = re.search(r"(?:to|from|for|account)\s+(\w+)", text)
    account = who.group(1) if who else "default"
    sign = -1 if re.search(r"remove|withdraw|subtract", text) else 1
    conn = connect()
    try:
        row = conn.execute("SELECT balance FROM funds WHERE account=?", (account,)).fetchone()
        balance = (row["balance"] if row else 0.0) + sign * amount
        if balance < 0:
            raise AgentError(f"insufficient funds in '{account}'", retryable=False)
        conn.execute("INSERT INTO funds (account, balance) VALUES (?,?) "
                     "ON CONFLICT(account) DO UPDATE SET balance=excluded.balance", (account, balance))
        conn.commit()
    finally:
        conn.close()
    return f"{account} balance is {balance:.2f}"
