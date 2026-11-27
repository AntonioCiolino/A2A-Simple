"""Add or remove funds on an account, persisted in the funds table. Every change is announced to the notifier
(found by its "notify" tag, or NOTIFIER_URL) over A2A. The notification is best effort: it never fails or undoes the change."""
import json
import re
import sys

from src.agents import AgentError, Rejected, peers
from src.store.db import connect

NAME = "funds"
DESCRIPTION = "Add or remove funds, or check an account balance, e.g. 'add 50 to alice', 'remove 20 from alice' or 'check alice's balance'."
EXAMPLES = ['add 50 to alice', 'remove 20 from alice', "deposit 100 into bob's account", 'withdraw 30 from bob', 'top up carol with 15 dollars', "take 5 dollars out of dave's balance", "check alice's balance"]  # sample requests; published in the Agent Card for routing


async def run(input: str) -> str:
    text = input.lower()
    amount = re.search(r"(\d+(?:\.\d+)?)", text)
    if not amount and CHECK.search(text):
        return check(text)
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
    await notify(account, sign * amount, balance)
    return f"{account} balance is {balance:.2f}"


CHECK = re.compile(r"\b(check|balance|how much|account (?:of|for))\b")  # read-only request; "open an account" is not one
# Words in a balance check that are never the account name.
FILLER = {"check", "balance", "balances", "account", "accounts", "what", "whats", "is", "the", "of", "for", "in", "on",
          "how", "much", "show", "me", "please", "my", "a", "an", "current", "money", "there", "does", "do", "have",
          "has", "s", "tell", "get", "see", "look", "up", "at", "and", "left", "remaining", "funds", "can", "you", "i"}


def owner(text: str, conn) -> str:
    """Account named in a balance check: "tom's account", "toms account", "account for tom", "check tom".
    The first word that is not filler. "toms" means "tom" when only "tom" exists. No name at all: "default"."""
    words = [w for w in re.findall(r"[a-z0-9_]+", text.replace("\u2019", "'").replace("'s", "")) if w not in FILLER]
    if not words:
        return "default"
    name = words[0]
    exists = lambda a: conn.execute("SELECT 1 FROM funds WHERE account=?", (a,)).fetchone() is not None
    if not exists(name) and name.endswith("s") and exists(name[:-1]):
        return name[:-1]
    return name


def check(text: str) -> str:
    """Read only: report a balance. Nothing changes, so nothing is announced."""
    conn = connect()
    try:
        account = owner(text, conn)
        row = conn.execute("SELECT balance FROM funds WHERE account=?", (account,)).fetchone()
    finally:
        conn.close()
    return f"{account} balance is {row['balance']:.2f}" if row else f"no account named '{account}'"


async def notify(account: str, change: float, balance: float) -> None:
    """Agent to agent: funds -> notifier. The money has already moved, so a failed notification is logged, not raised."""
    verb = "added to" if change >= 0 else "removed from"
    body = f"{abs(change):.2f} {verb} {account}; balance is {balance:.2f}"
    r = await peers.call(NAME, "notify", json.dumps({"title": "Funds changed", "body": body}), "NOTIFIER_URL")
    if r["status"] != "completed":
        print(f"funds: notification not sent: {r['status']}: {r['text']}", file=sys.stderr)
