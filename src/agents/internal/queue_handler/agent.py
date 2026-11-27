"""Holds items in the durable queue_items table; enqueue and drain on request."""
import re

from src.agents import Rejected
from src.store.db import connect

NAME = "queue_handler"
DESCRIPTION = "Durable queue: 'enqueue <item>' stores it, 'drain' returns and clears all items."
EXAMPLES = ['enqueue seed item', 'queue: buy tickets', 'hold this order for later', 'drain the queue', 'dequeue everything', 'empty the queue and show me the items']  # sample requests; published in the Agent Card for routing
QUEUE = "default"


async def run(input: str) -> str:
    conn = connect()
    try:
        m = re.match(r"\s*(?:please\s+)?(enqueue|queue|hold)\s*:?\s*(.+)", input, re.I | re.S)
        if m:
            conn.execute("INSERT INTO queue_items (queue, payload) VALUES (?,?)", (QUEUE, m.group(2).strip()))
            conn.commit()
            return f"enqueued: {m.group(2).strip()}"
        if re.search(r"drain|dequeue", input, re.I):
            rows = conn.execute("SELECT id, payload FROM queue_items WHERE queue=? AND state='pending' "
                                "ORDER BY id", (QUEUE,)).fetchall()
            conn.executemany("UPDATE queue_items SET state='done' WHERE id=?", [(r["id"],) for r in rows])
            conn.commit()
            return f"drained {len(rows)}: " + "; ".join(r["payload"] for r in rows)
    finally:
        conn.close()
    raise Rejected(f"I keep a queue: say 'enqueue <item>' or 'drain'; I can't help with '{input}'.")
