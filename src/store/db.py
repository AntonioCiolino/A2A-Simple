import json
import sqlite3
import time
from pathlib import Path

from src import config

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path=None) -> sqlite3.Connection:
    conn = sqlite3.connect(path or config.DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA.read_text())
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(agents)")}
    for col, ddl in (("kind", "TEXT NOT NULL DEFAULT 'managed'"), ("url", "TEXT")):  # DBs made before external agents
        if col not in cols:
            conn.execute(f"ALTER TABLE agents ADD COLUMN {col} {ddl}")
    conn.commit()
    return conn


def add_event(conn: sqlite3.Connection, kind: str, ref_id: str | None, body) -> None:
    """Record a row in events (the UI streams this table). body may be a dict."""
    text = body if isinstance(body, str) else json.dumps(body)
    conn.execute("INSERT INTO events (ts, kind, ref_id, body) VALUES (?,?,?,?)",
                 (time.time(), kind, ref_id, text))
    conn.commit()


def list_events(conn, since_id: int = 0, limit: int = 500) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM events WHERE id > ? ORDER BY id LIMIT ?", (since_id, limit)).fetchall()


def events_for(conn, ref_ids: list[str], needle: str | None = None) -> list[sqlite3.Row]:
    """Events about one message: rows whose ref_id is in ref_ids, or whose body mentions `needle` (the request's message_id)."""
    ids = [r for r in ref_ids if r]
    marks = ",".join("?" * len(ids)) or "NULL"
    sql = f"SELECT * FROM events WHERE ref_id IN ({marks})" + (" OR body LIKE ?" if needle else "") + " ORDER BY id"
    return conn.execute(sql, [*ids, *([f"%{needle}%"] if needle else [])]).fetchall()


# --- bus messages: pending -> in_flight -> done | dead -------------------------------
def insert_message(conn, topic: str, key, payload: dict, msg_id: str) -> None:
    now = time.time()
    conn.execute("INSERT INTO bus_messages (id, topic, key, payload, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                 (msg_id, topic, key, json.dumps(payload), now, now))
    conn.commit()


def get_message(conn, msg_id: str):
    return conn.execute("SELECT * FROM bus_messages WHERE id=?", (msg_id,)).fetchone()


def list_messages(conn, state: str | None = None) -> list[sqlite3.Row]:
    if state:
        return conn.execute("SELECT * FROM bus_messages WHERE state=? ORDER BY created_at", (state,)).fetchall()
    return conn.execute("SELECT * FROM bus_messages ORDER BY created_at").fetchall()


def count_queued(conn, topic: str) -> int:  # pending (incl. parked) or in flight: not finished yet
    return conn.execute("SELECT COUNT(*) FROM bus_messages WHERE state IN ('pending','in_flight') AND topic=?", (topic,)).fetchone()[0]
def due_messages(conn, now: float) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM bus_messages WHERE state='pending' AND not_before<=? ORDER BY created_at, rowid",
                        (now,)).fetchall()


def set_state(conn, msg_id: str, state: str, error: str | None = None, attempts: int | None = None,
              not_before: float | None = None) -> None:
    """Move a message to `state`. Keeps old attempts/not_before/last_error unless given."""
    conn.execute("UPDATE bus_messages SET state=?, last_error=COALESCE(?, last_error), "
                 "attempts=COALESCE(?, attempts), not_before=COALESCE(?, not_before), updated_at=? WHERE id=?",
                 (state, error, attempts, not_before, time.time(), msg_id))
    conn.commit()


def reset_in_flight(conn) -> int:
    """Boot recovery: everything that was in flight goes back to pending."""
    n = conn.execute("UPDATE bus_messages SET state='pending', updated_at=? WHERE state='in_flight'",
                     (time.time(),)).rowcount
    conn.commit()
    return n


def stale_in_flight(conn, older_than: float) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM bus_messages WHERE state='in_flight' AND updated_at<?", (older_than,)).fetchall()


# --- agents ---------------------------------------------------------------------------
def put_agent(conn, agent_id: str, spec: dict, port: int | None = None, status: str = "down",
              kind: str = "managed", url: str | None = None) -> None:
    conn.execute("INSERT INTO agents (id, spec_json, port, status, kind, url) VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
                 "spec_json=excluded.spec_json, port=excluded.port, status=excluded.status, kind=excluded.kind, url=excluded.url",
                 (agent_id, json.dumps(spec), port, status, kind, url))
    conn.commit()


def get_agent(conn, agent_id: str):
    return conn.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()


def list_agents(conn) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM agents ORDER BY id").fetchall()


def set_agent_status(conn, agent_id: str, status: str, port: int | None = None) -> None:
    conn.execute("UPDATE agents SET status=?, port=COALESCE(?, port) WHERE id=?", (status, port, agent_id))
    conn.commit()


def delete_message(conn, msg_id: str) -> None:
    conn.execute("DELETE FROM bus_messages WHERE id=?", (msg_id,))
    conn.commit()


def delete_agent(conn, agent_id: str) -> None:
    conn.execute("DELETE FROM agents WHERE id=?", (agent_id,))
    conn.commit()


# --- results (idempotency by message_id) ----------------------------------------------
def get_result(conn, message_id: str) -> str | None:
    row = conn.execute("SELECT body FROM results WHERE message_id=?", (message_id,)).fetchone()
    return row["body"] if row else None


def put_result(conn, message_id: str, body: str) -> bool:
    """Store a result once. Returns False if one already existed (first write wins)."""
    n = conn.execute("INSERT OR IGNORE INTO results (message_id, body) VALUES (?,?)", (message_id, body)).rowcount
    conn.commit()
    return n == 1
