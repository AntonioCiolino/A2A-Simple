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
    return conn


def add_event(conn: sqlite3.Connection, kind: str, ref_id: str | None, body) -> None:
    """Record a row in events (the UI streams this table). body may be a dict."""
    text = body if isinstance(body, str) else json.dumps(body)
    conn.execute("INSERT INTO events (ts, kind, ref_id, body) VALUES (?,?,?,?)",
                 (time.time(), kind, ref_id, text))
    conn.commit()
