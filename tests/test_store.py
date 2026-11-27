from src.store import db


def test_message_transitions(conn):
    db.insert_message(conn, "a.b", None, {"n": 1}, "m1")
    assert db.get_message(conn, "m1")["state"] == "pending"
    assert [r["id"] for r in db.due_messages(conn, 1e12)] == ["m1"]
    db.set_state(conn, "m1", "in_flight")
    assert db.due_messages(conn, 1e12) == []
    db.set_state(conn, "m1", "pending", "boom", attempts=1, not_before=1e12)
    assert db.due_messages(conn, 1.0) == []
    db.set_state(conn, "m1", "done")
    m = db.get_message(conn, "m1")
    assert (m["state"], m["attempts"], m["last_error"]) == ("done", 1, "boom")


def test_reset_in_flight(conn):
    db.insert_message(conn, "a", None, {}, "m1")
    db.set_state(conn, "m1", "in_flight")
    assert db.reset_in_flight(conn) == 1
    assert db.get_message(conn, "m1")["state"] == "pending"


def test_events_since_id(conn):
    db.add_event(conn, "k", "r1", {"a": 1})
    db.add_event(conn, "k", "r2", "text")
    rows = db.list_events(conn)
    assert [r["ref_id"] for r in rows] == ["r1", "r2"]
    assert [r["ref_id"] for r in db.list_events(conn, rows[0]["id"])] == ["r2"]


def test_agents_crud(conn):
    db.put_agent(conn, "a1", {"name": "x"}, 9100, "up")
    db.set_agent_status(conn, "a1", "down")
    a = db.get_agent(conn, "a1")
    assert (a["port"], a["status"]) == (9100, "down")
    db.put_agent(conn, "a1", {"name": "y"}, 9101, "up")
    assert len(db.list_agents(conn)) == 1 and db.get_agent(conn, "a1")["port"] == 9101
    db.delete_agent(conn, "a1")
    assert db.get_agent(conn, "a1") is None


def test_results_first_write_wins(conn):
    assert db.get_result(conn, "m") is None
    assert db.put_result(conn, "m", "one") is True
    assert db.put_result(conn, "m", "two") is False
    assert db.get_result(conn, "m") == "one"


def test_survives_reopen(db_path):
    c = db.connect(db_path)
    db.insert_message(c, "a", None, {"k": "v"}, "m1")
    db.set_state(c, "m1", "dead", "bad")
    db.put_agent(c, "a1", {}, 9100, "up")
    db.put_result(c, "m1", "r")
    db.add_event(c, "k", "m1", "b")
    c.close()
    c = db.connect(db_path)
    assert db.get_message(c, "m1")["state"] == "dead"
    assert db.get_agent(c, "a1")["port"] == 9100
    assert db.get_result(c, "m1") == "r"
    assert len(db.list_events(c)) == 1
    c.close()
