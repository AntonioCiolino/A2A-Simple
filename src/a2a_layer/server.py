"""A2A agent server: Agent Card + an executor that runs the skill matching the incoming text."""
import json

from starlette.applications import Starlette
from a2a.helpers import new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandlerV2
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater

from src.agents import AgentError
from src.store import db
from .card import make_card


def pick_skill(skills, text: str):
    """The router already chose the agent type, so a one-skill agent runs it; several skills match by name."""
    if len(skills) == 1:
        return skills[0]
    return next((s for s in skills if s.NAME in text.lower()), None)


class SkillExecutor(AgentExecutor):
    def __init__(self, skills, conn):
        self.skills, self.conn = skills, conn

    def _stored(self, mid):
        row = self.conn.execute("SELECT body FROM results WHERE message_id=?", (mid,)).fetchone()
        return json.loads(row[0]) if row else None

    def _store(self, mid, state, text):
        self.conn.execute("INSERT OR REPLACE INTO results (message_id, body) VALUES (?,?)",
                          (mid, json.dumps({"state": state, "text": text})))
        self.conn.commit()

    async def execute(self, context, event_queue):
        msg = context.message
        await event_queue.enqueue_event(new_task_from_user_message(msg))
        up = TaskUpdater(event_queue, context.task_id, context.context_id)
        done = self._stored(msg.message_id)  # duplicate delivery: return the stored result, run nothing
        if done is None:
            skill = pick_skill(self.skills, context.get_user_input())
            try:
                if skill is None:
                    raise AgentError("no skill matches the request", retryable=False)
                done = {"state": "completed", "text": await skill.run(context.get_user_input())}
            except AgentError as e:
                done = {"state": "failed", "text": f"{'retryable' if e.retryable else 'fatal'}:{e}"}
            except Exception as e:  # unexpected skill crash: treat as fatal
                done = {"state": "failed", "text": f"fatal:{e}"}
            self._store(msg.message_id, done["state"], done["text"])
        reply = up.new_agent_message([new_text_part(done["text"])])
        await (up.complete(reply) if done["state"] == "completed" else up.failed(reply))

    async def cancel(self, context, event_queue):
        await TaskUpdater(event_queue, context.task_id, context.context_id).cancel()


def build_app(spec, skills, url: str = "http://localhost", db_path=None):
    """ASGI app serving the Agent Card and the A2A JSON-RPC endpoint for one agent."""
    card = make_card(spec, skills, url)
    handler = DefaultRequestHandlerV2(SkillExecutor(skills, db.connect(db_path)), InMemoryTaskStore(), card)
    return Starlette(routes=create_agent_card_routes(card) + create_jsonrpc_routes(handler, "/"))
