"""A2A protocol alignment, against real agent servers: results are artifacts, out-of-scope requests are REJECTED,
missing details are INPUT_REQUIRED and continue on the same task, failures declare retryability through the
retry extension in the Agent Card. End to end: rejected and input_required are answers on the bus, never dead letters."""
import json
import uuid
import httpx
import pytest
from a2a.client import ClientConfig, create_client
from a2a.helpers import new_text_message
from a2a.types import Role, SendMessageRequest, TaskState
from src.a2a_layer.card import RETRY_EXTENSION
from src.a2a_layer.client import send_task
from src.bus import topics
from src.bus.sqlite_bus import SqliteBus
from src.factory.factory import Factory
from src.orchestrator.delivery import Delivery
from src.orchestrator.router import Router
from src.store import db
from src.ui.app import consume_results
from tests.stubs import stub
from tests.test_bus import until


@pytest.fixture
async def env(db_path):
    bus = SqliteBus(db.connect(db_path), poll=0.05, backoff_base=0.05)
    f = Factory(bus, db_path, health_interval=60, planner=stub())
    await bus.start()
    agents = {}

    async def agent(t):
        if t not in agents:
            agents[t] = (await f.create_agent("x", skills=[t]))["url"]
        return agents[t]
    yield bus, f, agent
    await f.close()
    await bus.close()


async def raw_task(url, text, task_id=None, context_id=None):
    """The A2A Task exactly as the agent returns it."""
    msg = new_text_message(text, role=Role.ROLE_USER)
    msg.message_id = uuid.uuid4().hex
    if task_id:
        msg.task_id, msg.context_id = task_id, context_id
    async with httpx.AsyncClient(timeout=10) as http:
        client = await create_client(url, ClientConfig(streaming=False, httpx_client=http))
        async for resp in client.send_message(SendMessageRequest(message=msg)):
            if resp.HasField("task"):
                return resp.task


async def test_card_declares_the_retry_extension(env):
    _, _, agent = env
    async with httpx.AsyncClient() as http:
        card = (await http.get(await agent("funds") + "/.well-known/agent-card.json")).json()
    [ext] = card["capabilities"]["extensions"]
    assert ext["uri"] == RETRY_EXTENSION and ext.get("required", False) is False and "REJECTED" in ext["description"]


async def test_completed_result_is_an_artifact(env):
    _, _, agent = env
    task = await raw_task(await agent("grocery_price"), "price of milk")
    assert task.status.state == TaskState.TASK_STATE_COMPLETED
    assert [a.name for a in task.artifacts] == ["result"] and task.artifacts[0].parts[0].text == "milk costs $1.20"
    assert (await send_task(await agent("grocery_price"), uuid.uuid4().hex, "price of milk"))["text"] == "milk costs $1.20"


@pytest.mark.parametrize("agent_type,text", [("grocery_price", "what is the price of gold"), ("funds", "how do I open a bank account"),
                                             ("queue_handler", "put the milk in the fridge")])
async def test_out_of_scope_is_rejected_with_a_reason(env, agent_type, text):
    _, _, agent = env
    task = await raw_task(await agent(agent_type), text)
    assert task.status.state == TaskState.TASK_STATE_REJECTED and "can't help" in task.status.message.parts[0].text
    assert not task.artifacts


@pytest.mark.parametrize("text,retryable", [("boom retry", True), ("boom", False)])
async def test_failed_task_carries_retryability_in_extension_metadata(env, text, retryable):
    _, _, agent = env
    task = await raw_task(await agent("boom"), text)
    assert task.status.state == TaskState.TASK_STATE_FAILED
    assert task.status.message.metadata[RETRY_EXTENSION]["retryable"] is retryable
    assert (await send_task(await agent("boom"), uuid.uuid4().hex, text))["retryable"] is retryable


async def test_input_required_then_the_answer_continues_the_same_task(env):
    _, _, agent = env
    url = await agent("route_call")
    q = await raw_task(url, "make a phone call")
    assert q.status.state == TaskState.TASK_STATE_INPUT_REQUIRED and "sales, support, billing" in q.status.message.parts[0].text
    a = await raw_task(url, "billing please", q.id, q.context_id)
    assert a.id == q.id and a.context_id == q.context_id  # same task, same context
    assert a.status.state == TaskState.TASK_STATE_COMPLETED and a.artifacts[0].parts[0].text.startswith("call routed to billing")


async def test_an_answer_that_still_misses_the_detail_is_declined_not_asked_again(env):
    _, _, agent = env
    url = await agent("route_call")
    q = await raw_task(url, "call my mother")
    a = await raw_task(url, "my mother, please", q.id, q.context_id)
    assert a.status.state == TaskState.TASK_STATE_REJECTED


async def test_on_the_bus_rejected_and_input_required_are_answers_and_a_reply_completes(env):
    """request.new -> router -> work.* -> delivery -> result.*: no dead letter; the reply goes back to the same task."""
    bus, f, agent = env
    conn = bus.conn
    for t in ("grocery_price", "route_call"):
        await agent(t)
    Router(bus, conn, stub()).start()
    Delivery(bus, conn).start()
    consume_results(bus)
    results = lambda: {json.loads(m["payload"])["message_id"]: json.loads(m["payload"]) for m in db.list_messages(conn)
                       if m["topic"].startswith(topics.RESULT)}
    await bus.publish(topics.REQUEST_NEW, {"message_id": "g1", "text": "price of gold"})
    await bus.publish(topics.REQUEST_NEW, {"message_id": "c1", "text": "route a call"})
    await until(lambda: {"g1", "c1"} <= set(results()), timeout=10)
    assert results()["g1"]["status"] == "rejected" and "can't help" in results()["g1"]["text"]
    assert results()["c1"]["status"] == "input_required" and "destination" in results()["c1"]["text"]
    await bus.publish(topics.REQUEST_NEW, {"message_id": "c2", "text": "support", "reply_to": "c1"})
    await until(lambda: "c2" in results(), timeout=10)
    assert results()["c2"]["status"] == "done" and results()["c2"]["text"].startswith("call routed to support")
    assert not db.list_messages(conn, "dead")
