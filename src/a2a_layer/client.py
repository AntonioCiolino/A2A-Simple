"""A2A client: send one text message and report (status, text, retryable)."""
import httpx
from a2a.client import ClientConfig, create_client
from a2a.helpers import get_message_text, new_text_message
from a2a.types import Role, SendMessageRequest, TaskState


async def send(agent_url: str, message_id: str, text: str, timeout: float = 10.0):
    """Returns ("completed"|"failed", text, retryable) or ("unreachable", reason, True).
    "unreachable" means transport failure or timeout, never a skill result."""
    msg = new_text_message(text, role=Role.ROLE_USER)
    msg.message_id = message_id
    try:
        async with httpx.AsyncClient(timeout=timeout) as http:
            client = await create_client(agent_url, ClientConfig(streaming=False, httpx_client=http))
            task = None
            async for resp in client.send_message(SendMessageRequest(message=msg)):
                if resp.HasField("task"):
                    task = resp.task
    except Exception as e:
        return "unreachable", f"{type(e).__name__}: {e}", True
    if task is None:
        return "unreachable", "no task in response", True
    out = get_message_text(task.status.message) if task.status.HasField("message") else ""
    if task.status.state == TaskState.TASK_STATE_COMPLETED:
        return "completed", out, False
    return "failed", out, out.startswith("retryable:")
