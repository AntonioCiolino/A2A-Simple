"""Delivery: work.<agent_id> -> A2A send -> result.<task_id>, then ack or nack. Idempotent on message_id."""
import json
from src import config
from src.a2a_layer.client import send
from src.bus import topics
from src.bus.bus import Bus, Message
from src.store import db
class Delivery:
    def __init__(self, bus: Bus, conn, timeout: float = 10.0):
        self.bus, self.conn, self.timeout = bus, conn, timeout
    def start(self) -> None:
        self.bus.subscribe(topics.WORK + "*", self.handle, "delivery")
    async def _result(self, p: dict, status: str, text: str) -> None:
        await self.bus.publish(topics.result(p["task_id"]), {"message_id": p["message_id"], "status": status, "text": text})
    async def handle(self, msg: Message) -> None:
        p = msg.payload
        key = "delivery:" + p["message_id"]  # own key: the agent server stores its own row under the bare id
        stored = db.get_result(self.conn, key)
        if stored:  # duplicate delivery: repeat the stored result, run nothing
            r = json.loads(stored)
            await self._result(p, r["status"], r["text"])
            return await self.bus.ack(msg.id)
        row = db.get_agent(self.conn, msg.topic[len(topics.WORK):])
        if row is None or row["port"] is None:
            status, text, retryable = "unreachable", "unknown agent", True
        else:
            status, text, retryable = await send(f"http://127.0.0.1:{row['port']}", p["message_id"], p["text"], self.timeout)
        if status == "completed":
            db.put_result(self.conn, key, json.dumps({"status": "done", "text": text}))
            await self._result(p, "done", text)
            return await self.bus.ack(msg.id)
        max_retries = getattr(self.bus, "max_retries", config.MAX_RETRIES)
        dead = not retryable or msg.attempts + 1 >= max_retries
        await self._result(p, "dead" if dead else "failed", text)
        await self.bus.nack(msg.id, text, retryable)
