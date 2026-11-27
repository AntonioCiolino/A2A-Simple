"""A2A agent server: Agent Card + an executor that runs the skill matching the incoming text.
How a skill ends maps onto A2A task states (see src/agents/__init__.py):
completed (result as an artifact) | rejected | input_required (multi-turn: the answer continues the task) | failed."""
import asyncio
import json
from starlette.applications import Starlette
from a2a.helpers import get_message_text, new_task_from_user_message, new_text_part
from a2a.server.agent_execution import AgentExecutor
from a2a.server.request_handlers import DefaultRequestHandlerV2
from a2a.server.routes import create_agent_card_routes, create_jsonrpc_routes
from a2a.server.tasks import InMemoryTaskStore, TaskUpdater
from src.agents import AgentError, NeedsInput, Rejected
from src.store import db
from .card import CALLER, RETRY_EXTENSION, make_card


def pick_skill(skills, text: str):
    """The router already chose the agent type, so a one-skill agent runs it; several skills match by name."""
    if len(skills) == 1:
        return skills[0]
    return next((s for s in skills if s.NAME in text.lower()), None)


def conversation(task, latest: str) -> str:
    """For a follow-up on an input_required task: the user's earlier turns plus the answer, one per line."""
    if task is None:
        return latest
    turns = [get_message_text(m) for m in task.history if m.role == 1]  # ROLE_USER
    if not turns or turns[-1] != latest:
        turns.append(latest)
    return "\n".join(turns)


def _caller(msg) -> str | None:
    """The caller named in the message metadata (see client.send_task), or None."""
    meta = msg.metadata
    return str(meta[CALLER]) if meta is not None and CALLER in meta else None


class SkillExecutor(AgentExecutor):
    def __init__(self, skills, conn):
        self.skills, self.conn = skills, conn
        self._busy = {}  # message_id -> lock: a duplicate that arrives while the first copy runs waits, then replays

    def _stored(self, mid):
        row = self.conn.execute("SELECT body FROM results WHERE message_id=?", (mid,)).fetchone()
        return json.loads(row[0]) if row else None

    def _store(self, mid, done):
        self.conn.execute("INSERT OR REPLACE INTO results (message_id, body) VALUES (?,?)", (mid, json.dumps(done)))
        self.conn.commit()

    async def _run(self, text, asked_before: bool) -> dict:
        skill = pick_skill(self.skills, text)
        try:
            if skill is None:
                raise Rejected("no skill of this agent matches the request")
            return {"state": "completed", "text": await skill.run(text)}
        except NeedsInput as e:
            if asked_before:  # asked once already and the answer did not help: decline instead of asking forever
                return {"state": "rejected", "text": f"still missing what I need: {e}"}
            return {"state": "input_required", "text": str(e)}
        except Rejected as e:
            return {"state": "rejected", "text": str(e)}
        except AgentError as e:
            return {"state": "failed", "text": f"{'retryable' if e.retryable else 'fatal'}:{e}", "retryable": e.retryable}
        except Exception as e:  # unexpected skill crash: treat as fatal
            return {"state": "failed", "text": f"fatal:{e}", "retryable": False}

    async def execute(self, context, event_queue):
        msg, task = context.message, context.current_task
        if task is None:
            await event_queue.enqueue_event(new_task_from_user_message(msg))
        up = TaskUpdater(event_queue, context.task_id, context.context_id)
        done = await self._locked_once(context, msg, task)
        await self._reply(up, done)

    async def _locked_once(self, context, msg, task) -> dict:
        """Run the skill once per message id. A duplicate returns the stored result and runs nothing; a duplicate that
        arrives while the first copy is still running waits for it (one lock per message id in this agent process)."""
        lock = self._busy.setdefault(msg.message_id, asyncio.Lock())
        try:
            async with lock:
                return self._stored(msg.message_id) or await self._run_and_store(context, msg, task)
        finally:  # safe to drop: the result is stored before the lock is released, so a later copy finds it
            self._busy.pop(msg.message_id, None)

    async def _run_and_store(self, context, msg, task) -> dict:
        trace = {"agent": self.skills[0].NAME if self.skills else None, "caller": _caller(msg), "message_id": msg.message_id}
        db.add_event(self.conn, "a2a", context.task_id, {**trace, "phase": "start", "text": context.get_user_input()[:200]})
        done = await self._run(conversation(task, context.get_user_input()), asked_before=task is not None)
        self._store(msg.message_id, done)
        db.add_event(self.conn, "a2a", context.task_id, {**trace, "phase": "finish", "state": done["state"], "text": done["text"][:200]})
        return done

    async def _reply(self, up, done) -> None:
        if done["state"] == "completed":  # the output is an artifact; the status carries no payload
            await up.add_artifact([new_text_part(done["text"])], name="result")
            await up.complete()
            return
        reply = up.new_agent_message([new_text_part(done["text"])])
        if done["state"] == "failed":
            reply.metadata.update({RETRY_EXTENSION: {"retryable": bool(done.get("retryable"))}})
            await up.failed(reply)
        elif done["state"] == "rejected":
            await up.reject(reply)
        else:
            await up.requires_input(reply)

    async def cancel(self, context, event_queue):
        await TaskUpdater(event_queue, context.task_id, context.context_id).cancel()


def build_app(spec, skills, url: str = "http://localhost", db_path=None):
    """ASGI app serving the Agent Card and the A2A JSON-RPC endpoint for one agent."""
    card = make_card(spec, skills, url)
    handler = DefaultRequestHandlerV2(SkillExecutor(skills, db.connect(db_path)), InMemoryTaskStore(), card)
    return Starlette(routes=create_agent_card_routes(card) + create_jsonrpc_routes(handler, "/"))
