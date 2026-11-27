"""Router: request.new -> work.<agent_id>, or ask the factory for a new agent and wait for it."""
import json
from src.bus import topics
from src.bus.bus import Bus, Message
from src.factory.spec import plan_skills
from src.store import db
def find_agent(conn, text: str) -> str | None:
    """Id of the first live agent that has a skill the request needs (None if no match)."""
    wanted = set(plan_skills(text))
    for row in db.list_agents(conn):
        if row["status"] != "down" and wanted & set(json.loads(row["spec_json"]).get("skills", [])):
            return row["id"]
    return None
class Router:
    def __init__(self, bus: Bus, conn):
        self.bus, self.conn = bus, conn
    def start(self) -> None:
        self.bus.subscribe(topics.REQUEST_NEW, self.handle, "router")
    async def handle(self, msg: Message) -> None:
        mid, text = msg.payload["message_id"], msg.payload["text"]
        agent_id = find_agent(self.conn, text)
        if agent_id:
            await self.bus.publish(topics.work(agent_id), {"message_id": mid, "task_id": mid, "text": text}, key=mid)
            await self.bus.ack(msg.id)
            return
        if msg.attempts == 0:  # ask once; later redeliveries only wait for agent.up (a row in agents)
            await self.bus.publish(topics.FACTORY_CREATE, {"goal_prompt": text, "request_id": mid}, key=mid)
        # Redelivered with backoff. If the factory never delivers a matching agent the bus dead-letters it.
        await self.bus.nack(msg.id, "no_route", retryable=True)
