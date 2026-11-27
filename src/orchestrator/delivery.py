"""Delivery: work.<agent_id> -> A2A send -> result.<task_id>, then ack or nack. Idempotent on message_id.
One LangGraph run per message: receive -> replay | deliver -> result | park | fail.
The A2A task state decides the path: completed, rejected and input_required are answers (result, acked; rejected is
"not my feature set", not an error); failed goes to fail (retry or dead letter); unreachable parks (external) or fails.
An input_required answer records the A2A task and context, so the user's reply continues that same task."""
import json
import time
from src import config
from src.a2a_layer.client import send_task
from src.bus import topics
from src.bus.bus import Bus, Message
from src.store import db
from . import graph as g
ANSWERS = {"completed": "done", "rejected": "rejected", "input_required": "input_required"}  # A2A state -> result status


def conversation_key(message_id: str) -> str:
    return "conversation:" + message_id


class Delivery:
    def __init__(self, bus: Bus, conn, timeout: float = 10.0):
        self.bus, self.conn, self.timeout = bus, conn, timeout
        nodes = {"receive": self.receive, "replay": self.replay, "deliver": self.deliver,
                 "result": self.result, "park": self.park, "fail": self.fail}
        self.graph = g.build(bus, nodes, [(n, g.END) for n in ("replay", "result", "park", "fail")], {
            "receive": (lambda s: "replay" if s["stored"] else "deliver", ["replay", "deliver"]),
            "deliver": (lambda s: "result" if s["status"] in ANSWERS else "park" if s["park"] else "fail",
                        ["result", "park", "fail"]),
        })
    def start(self) -> None:
        self.bus.subscribe(topics.WORK + "*", self.handle, "delivery")
    async def handle(self, msg: Message) -> None:
        await g.run(self.bus, self.graph, msg)
    async def _result(self, p: dict, status: str, text: str, **extra) -> None:
        await self.bus.publish(topics.result(p["task_id"]), {"message_id": p["message_id"], "status": status, "text": text, **extra})
    async def receive(self, s):
        key = "delivery:" + s["msg"].payload["message_id"]  # own key: the agent server stores its own row under the bare id
        return {"key": key, "stored": db.get_result(self.conn, key)}
    async def replay(self, s):  # duplicate delivery: repeat the stored result, run nothing
        r = json.loads(s["stored"])
        await self._result(s["msg"].payload, r["status"], r["text"])
        return {"action": ("ack",)}
    async def deliver(self, s):
        msg, p = s["msg"], s["msg"].payload
        row = db.get_agent(self.conn, msg.topic[len(topics.WORK):])
        external = row is not None and row["kind"] == "external"
        url = row["url"] if external else row and row["port"] and f"http://127.0.0.1:{row['port']}"
        if not url:
            status, text, retryable, a2a = "unreachable", "unknown agent", True, {}
        else:  # a follow-up carries the A2A task/context of the question it answers
            a2a = await send_task(url, p["message_id"], p["text"], self.timeout, p.get("a2a_task_id"), p.get("a2a_context_id"), caller="orchestrator")
            status, text, retryable = a2a["status"], a2a["text"], a2a["retryable"]
        park = external and status == "unreachable"  # outside the run path: wait for it, no attempt consumed
        if park and msg.created_at and time.time() - msg.created_at > config.EXTERNAL_PARK_TTL:
            park, text, retryable = False, "park ttl expired: " + text, False
        return {"status": status, "out": text, "retryable": retryable, "park": park,
                "a2a": {"task_id": a2a.get("task_id"), "context_id": a2a.get("context_id"), "agent_id": msg.topic[len(topics.WORK):]}}
    async def result(self, s):
        status = ANSWERS[s["status"]]
        if status == "input_required":  # remember where the question came from: the reply continues this A2A task
            db.put_result(self.conn, conversation_key(s["msg"].payload["message_id"]), json.dumps(s["a2a"]))
        await self._result(s["msg"].payload, status, s["out"], **({"agent_id": s["a2a"]["agent_id"]} if status == "input_required" else {}))
        body = json.dumps({"status": status, "text": s["out"]})
        # written by graph.run right before the ack, after the run: "stored" and "acked" become visible together
        return {"action": ("ack",), "commit": lambda: db.put_result(self.conn, s["key"], body)}
    async def park(self, s):
        db.add_event(self.conn, "park", s["msg"].id, {"topic": s["msg"].topic, "error": s["out"]})
        return {"action": ("park", time.time() + config.EXTERNAL_PARK_RETRY, s["out"])}
    async def fail(self, s):
        msg, text, retryable = s["msg"], s["out"], s["retryable"]
        max_retries = getattr(self.bus, "max_retries", config.MAX_RETRIES)
        dead = not retryable or msg.attempts + 1 >= max_retries
        await self._result(msg.payload, "dead" if dead else "failed", text)
        return {"action": ("nack", text, retryable)}
