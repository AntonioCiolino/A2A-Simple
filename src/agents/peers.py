"""Agent to agent over A2A: find a peer by capability tag in the core's registry, then call it.
Used by agents that need another agent (d20 -> email_router -> notifier). The bus is not involved: the calling agent is
an A2A client of its peer, exactly as the core's delivery is an A2A client of every agent."""
import os
import uuid
import httpx
from src import config
from src.a2a_layer.client import send_task


async def find(tag: str, override_env: str | None = None, core_url: str | None = None) -> str | None:
    """URL of a live agent whose Agent Card has `tag`. `override_env` (e.g. NOTIFIER_URL) wins when set; otherwise
    GET $CORE_URL/registry?tag=<tag> and take the first card's interface URL. None when nothing is found."""
    if override_env and os.getenv(override_env):
        return os.environ[override_env]
    try:
        async with httpx.AsyncClient(timeout=2) as http:
            cards = (await http.get((core_url or config.CORE_URL) + "/registry", params={"tag": tag})).json()["agents"]
        return cards[0]["supportedInterfaces"][0]["url"] if cards else None
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None


async def call(caller: str, tag: str, text: str, override_env: str | None = None) -> dict:
    """Find a peer with `tag` and send it `text` as a new A2A task (fresh message id), naming `caller` in the message
    metadata so the call shows up as caller -> peer. Returns send_task's dict; status 'unreachable' when no peer exists."""
    url = await find(tag, override_env)
    if url is None:
        return {"status": "unreachable", "text": f"no live agent with the {tag!r} tag in the core registry", "retryable": True}
    return await send_task(url, uuid.uuid4().hex, text, caller=caller)
