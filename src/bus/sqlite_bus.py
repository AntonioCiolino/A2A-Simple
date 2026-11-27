import asyncio
import json
import time
import uuid
from src import config
from src.bus.bus import Bus, Handler, Message
from src.store import db


def _match(pattern: str, topic: str) -> bool:
    return topic.startswith(pattern[:-1]) if pattern.endswith("*") else pattern == topic


class SqliteBus(Bus):
    """Reference bus. State lives in bus_messages; an asyncio Event wakes delivery, a poll is the safety net.
    Subscribers in the same group compete for a message; a message goes to one group (the first that matches)."""

    def __init__(self, conn=None, max_retries=None, backoff_base=None, visibility_timeout=None, poll=1.0):
        self.conn = conn or db.connect()
        self.max_retries = config.MAX_RETRIES if max_retries is None else max_retries
        self.backoff_base = config.BACKOFF_BASE if backoff_base is None else backoff_base
        self.visibility = config.VISIBILITY_TIMEOUT if visibility_timeout is None else visibility_timeout
        self.poll = poll
        self.subs: list[tuple[str, Handler, str]] = []
        self.rr = 0
        self.wake = asyncio.Event()
        self.task: asyncio.Task | None = None
        self.running: set[asyncio.Task] = set()

    async def publish(self, topic, payload, key=None) -> str:
        msg_id = uuid.uuid4().hex
        db.insert_message(self.conn, topic, key, payload, msg_id)  # durable before we return
        db.add_event(self.conn, "publish", msg_id, {"topic": topic, "payload": payload})
        self.wake.set()
        return msg_id

    def subscribe(self, topic_pattern, handler, group) -> None:
        self.subs.append((topic_pattern, handler, group))
        self.wake.set()

    async def ack(self, msg_id) -> None:
        db.set_state(self.conn, msg_id, "done")

    async def nack(self, msg_id, error, retryable=True) -> None:
        row = db.get_message(self.conn, msg_id)
        if row is None:  # unknown id: nothing to retry
            return
        attempts = row["attempts"]
        if not retryable or attempts + 1 >= self.max_retries:
            self._dead(msg_id, error, attempts + 1)
        else:
            delay = self.backoff_base * 2 ** attempts
            db.set_state(self.conn, msg_id, "pending", error, attempts + 1, time.time() + delay)
            self.wake.set()

    async def park(self, msg_id, not_before, reason="") -> None:
        if db.get_message(self.conn, msg_id) is None:
            return
        db.set_state(self.conn, msg_id, "pending", reason or None, None, not_before)  # attempts untouched
        self.wake.set()

    async def queued(self, topic) -> int:
        return db.count_queued(self.conn, topic)

    def _dead(self, msg_id, error, attempts) -> None:
        db.set_state(self.conn, msg_id, "dead", error, attempts)
        db.add_event(self.conn, "dead", msg_id, {"error": error})

    async def replay_dead(self, msg_id) -> None:
        row = db.get_message(self.conn, msg_id)
        if row is None or row["state"] != "dead":  # only dead letters can be replayed
            return
        db.set_state(self.conn, msg_id, "pending", attempts=0, not_before=0)
        db.add_event(self.conn, "replay", msg_id, {})
        self.wake.set()

    async def delete_dead(self, msg_id) -> bool:
        row = db.get_message(self.conn, msg_id)
        if row is None or row["state"] != "dead":
            return False
        db.delete_message(self.conn, msg_id)
        db.add_event(self.conn, "dead_deleted", msg_id, {"topic": row["topic"]})
        return True

    async def start(self) -> None:
        db.reset_in_flight(self.conn)
        self.task = asyncio.create_task(self._loop())

    async def close(self) -> None:
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        for t in list(self.running):
            t.cancel()
        await asyncio.gather(*self.running, return_exceptions=True)
        self.conn.close()

    async def _loop(self) -> None:
        while True:
            self.wake.clear()
            self._reap()
            self._dispatch()
            try:
                await asyncio.wait_for(self.wake.wait(), self.poll)
            except asyncio.TimeoutError:
                pass

    def _reap(self) -> None:  # unacked past the visibility timeout: redeliver, or dead after too many tries
        for r in db.stale_in_flight(self.conn, time.time() - self.visibility):
            if r["attempts"] + 1 >= self.max_retries:
                self._dead(r["id"], "visibility timeout", r["attempts"] + 1)
            else:
                db.set_state(self.conn, r["id"], "pending", "visibility timeout", r["attempts"] + 1, 0)

    def _dispatch(self) -> None:
        for r in db.due_messages(self.conn, time.time()):
            subs = [s for s in self.subs if _match(s[0], r["topic"])]
            if not subs:
                continue
            group = subs[0][2]
            members = [s for s in subs if s[2] == group]
            handler = members[self.rr % len(members)][1]
            self.rr += 1
            try:
                payload = json.loads(r["payload"])
            except ValueError:  # unreadable row: dead-letter it instead of crashing the delivery loop
                self._dead(r["id"], "malformed payload", r["attempts"] + 1)
                continue
            db.set_state(self.conn, r["id"], "in_flight")
            msg = Message(r["id"], r["topic"], r["key"], payload, r["attempts"], r["created_at"])
            t = asyncio.create_task(self._run(handler, msg))
            self.running.add(t)
            t.add_done_callback(self.running.discard)

    async def _run(self, handler, msg) -> None:
        try:
            await handler(msg)
        except Exception as e:  # handler crashed: treat as retryable failure
            await self.nack(msg.id, repr(e))
