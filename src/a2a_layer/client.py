"""A2A client: send one text message (optionally continuing a task) and report how the task ended."""
import httpx
from a2a.client import ClientConfig, create_client
from a2a.helpers import get_artifact_text, get_message_text, new_text_message
from a2a.types import Role, SendMessageRequest, TaskState
from .card import CALLER, RETRY_EXTENSION

STATES = {TaskState.TASK_STATE_COMPLETED: "completed", TaskState.TASK_STATE_FAILED: "failed",
          TaskState.TASK_STATE_REJECTED: "rejected", TaskState.TASK_STATE_INPUT_REQUIRED: "input_required",
          TaskState.TASK_STATE_CANCELED: "canceled", TaskState.TASK_STATE_AUTH_REQUIRED: "auth_required"}


def _retryable(status_message, text: str) -> bool:
    """The retry extension (status message metadata) when the agent declares it; else the legacy `retryable:` prefix."""
    meta = status_message.metadata if status_message is not None else None
    if meta is not None and RETRY_EXTENSION in meta:
        ext = meta[RETRY_EXTENSION]  # a protobuf Struct: no .get()
        return bool(ext["retryable"]) if "retryable" in ext else False
    return text.startswith("retryable:")


async def send_task(agent_url: str, message_id: str, text: str, timeout: float = 10.0,
                    task_id: str | None = None, context_id: str | None = None, caller: str | None = None) -> dict:
    """{status, text, retryable, task_id, context_id}. status: completed | failed | rejected | input_required |
    canceled | auth_required | unreachable. task_id/context_id continue an input_required task (multi-turn).
    "unreachable" means transport failure or timeout, never a skill result."""
    msg = new_text_message(text, role=Role.ROLE_USER)
    msg.message_id = message_id
    if task_id:
        msg.task_id = task_id
    if context_id:
        msg.context_id = context_id
    if caller:  # who is calling (orchestrator, or an agent calling a peer): the receiving server records it
        msg.metadata.update({CALLER: caller})
    try:
        async with httpx.AsyncClient(timeout=timeout) as http:
            client = await create_client(agent_url, ClientConfig(streaming=False, httpx_client=http))
            task = None
            async for resp in client.send_message(SendMessageRequest(message=msg)):
                if resp.HasField("task"):
                    task = resp.task
    except Exception as e:
        return {"status": "unreachable", "text": f"{type(e).__name__}: {e}", "retryable": True}
    if task is None:
        return {"status": "unreachable", "text": "no task in response", "retryable": True}
    status = STATES.get(task.status.state, "failed")
    smsg = task.status.message if task.status.HasField("message") else None
    if status == "completed":  # the result is the task's artifacts (fall back to the status message)
        out = "\n".join(get_artifact_text(a) for a in task.artifacts) or (get_message_text(smsg) if smsg else "")
    else:
        out = get_message_text(smsg) if smsg else ""
    return {"status": status, "text": out, "retryable": status == "failed" and _retryable(smsg, out),
            "task_id": task.id, "context_id": task.context_id}


async def send(agent_url: str, message_id: str, text: str, timeout: float = 10.0):
    """Returns (status, text, retryable); status as in send_task."""
    r = await send_task(agent_url, message_id, text, timeout)
    return r["status"], r["text"], r["retryable"]
