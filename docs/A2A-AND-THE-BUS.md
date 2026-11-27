# A2A and the bus: what travels where

Two kinds of message move through this system, and they are kept apart on purpose:

| | Bus record | A2A message |
|---|---|---|
| Between | the core's own components (UI, router, delivery, factory) | the core and an agent, **or one agent and another** |
| Format | our JSON payload on a topic (`src/bus/topics.py`) | A2A JSON-RPC `SendMessage` -> `Task` (open standard) |
| Durable | yes: stored before `publish` returns, retried, dead-lettered | no: one HTTP call; the caller decides what to do with the outcome |
| Who sees it | only the core; agents never touch the bus | the two ends of the call |

The bridge between them is **delivery** (`src/orchestrator/delivery.py`): it takes a `work.<agent_id>` bus record, sends it as an A2A message, and publishes the A2A outcome as a `result.<task_id>` bus record. An agent only ever sees A2A.

Everything below was captured from one real run (`scripts/capture_a2a.py`): the core, the `email_router` core agent, and the `d20` add-on started from the command line.

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    box Core (one process)
        participant UI as UI
        participant BUS as Bus
        participant R as Router
        participant D as Delivery
        participant REG as Registry (GET /registry)
    end
    box Agents (A2A servers)
        participant DICE as d20 add-on
        participant MAIL as email_router core agent
    end
    U->>UI: "roll 2d6+3 and email it to billing"
    UI->>BUS: bus record request.new
    BUS->>R: deliver
    R->>BUS: bus record work.ext-d20-afed49 (planner chose d20)
    BUS->>D: deliver
    D->>DICE: A2A SendMessage
    DICE->>REG: who has the "email" tag?
    REG-->>DICE: email_router's Agent Card (URL http://127.0.0.1:9100)
    DICE->>MAIL: A2A SendMessage (agent to agent, no bus)
    MAIL-->>DICE: A2A Task COMPLETED, artifact "email routed to billing ..."
    DICE-->>D: A2A Task COMPLETED, artifact "2d6+3 ... email: ..."
    D->>BUS: bus record result.<task_id>
    BUS->>UI: deliver, shown to the user
```

## 1. The bus records (what the core keeps)

From `bus_messages` in `a2a.db`, in order. Each is a row with a state the bus manages.

```json
{"topic": "request.new", "state": "done", "attempts": 0,
 "payload": {"message_id": "6c8484c8497b498280e2f1a7e331bfeb", "text": "roll 2d6+3 and email it to billing"}}

{"topic": "work.ext-d20-afed49", "state": "done", "attempts": 0,
 "payload": {"message_id": "6c8484c8497b498280e2f1a7e331bfeb", "task_id": "6c8484c8497b498280e2f1a7e331bfeb",
             "text": "roll 2d6+3 and email it to billing"}}

{"topic": "result.6c8484c8497b498280e2f1a7e331bfeb", "state": "done", "attempts": 0,
 "payload": {"message_id": "6c8484c8497b498280e2f1a7e331bfeb", "status": "done",
             "text": "2d6+3: [6, 3] +3 = 12\nemail: email routed to billing (billing@example.com) [from: d20; to: -] (notification sent)"}}
```

- The router chose the topic `work.ext-d20-afed49`: the agent id is in the topic name. The planner's decision is an `events` row (`kind=plan`; here Laya was unsure and OpenAI chose `d20`).
- `message_id` is the same in all three. It becomes the A2A `messageId`, which is what makes a redelivery safe: the agent answers a repeated id from its stored result.
- If d20 had been down, the `work` record would have stayed `pending` (parked) with `attempts` 0 until d20 came back. If d20 had failed, `attempts` would count up and the record would end `dead`.

To see them yourself: `sqlite3 a2a.db "select topic, state, attempts, payload from bus_messages where topic not like 'event.%' order by created_at desc limit 3"`.

## 2. The A2A messages (what agents see)

### Core -> d20

Delivery sends one JSON-RPC request to the agent's URL. This is `SendMessage` from the A2A specification:

```json
POST http://127.0.0.1:9310
{"jsonrpc": "2.0", "id": "1f220430-...", "method": "SendMessage",
 "params": {"message": {"messageId": "demo-c4baf5d7", "role": "ROLE_USER", "parts": [{"text": "roll a d20"}]},
            "configuration": {}}}
```

The agent answers with a **Task**: an id, a context id, a final state, and the result as an artifact:

```json
{"jsonrpc": "2.0", "id": "1f220430-...",
 "result": {"task": {
   "id": "fde2fc1c-e64e-4ef8-8044-6c89f87d1474",
   "contextId": "a4aac3ec-85cd-4ecd-bb74-4b1e0f308d52",
   "status": {"state": "TASK_STATE_COMPLETED", "timestamp": "2026-11-27T20:52:02.892143Z"},
   "artifacts": [{"artifactId": "e82cc351-...", "name": "result", "parts": [{"text": "1d20: [11] = 11"}]}],
   "history": [{"messageId": "demo-c4baf5d7", "role": "ROLE_USER", "parts": [{"text": "roll a d20"}], "...": "..."}]}}}
```

### d20 -> email_router (agent to agent)

When the request mentions email, d20 makes **its own** A2A call. The bus is not involved: d20 is a client of `email_router` exactly as the core is a client of d20, using the same `send_task` function (`src/a2a_layer/client.py`).

First it discovers the peer by capability. `GET http://127.0.0.1:8000/registry?tag=email` returns Agent Cards:

```json
{"agents": [{"name": "email_router-ad5a79",
             "supportedInterfaces": [{"url": "http://127.0.0.1:9100", "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}],
             "skills": [{"id": "email_router", "tags": ["email_router", "email"], "...": "..."}], "...": "..."}]}
```

Then it sends the roll as an email request, with a new message id (a new task of its own):

```json
POST http://127.0.0.1:9100
{"jsonrpc": "2.0", "id": "ad48de3d-...", "method": "SendMessage",
 "params": {"message": {"messageId": "6895d6dbc203471ea3eb776ea60f7d55", "role": "ROLE_USER",
                        "parts": [{"text": "email to billing {\"from\": \"d20\", \"body\": \"1d20: [11] = 11\"}"}]},
            "configuration": {}}}
```

```json
{"jsonrpc": "2.0", "id": "ad48de3d-...",
 "result": {"task": {
   "id": "14f4629d-6525-4edc-afa1-cb1ba58994aa", "contextId": "8d83daa9-8bd9-4068-898a-1150d6e7819f",
   "status": {"state": "TASK_STATE_COMPLETED", "timestamp": "2026-11-27T20:52:03.057470Z"},
   "artifacts": [{"name": "result", "parts": [{"text": "email routed to billing (billing@example.com) [from: d20; to: -] (notification sent)"}]}]}}}
```

d20 appends that artifact to its own result. If `email_router` had been down, d20 would still complete its task and say `email not sent (unreachable)`: an agent-to-agent call has no bus behind it, so the calling agent owns the failure.

## 3. How the two map onto each other

| Bus (core) | A2A (agent) |
|---|---|
| `work.<agent_id>` payload `message_id` | `params.message.messageId` |
| `work.<agent_id>` payload `text` | `params.message.parts[0].text` |
| `a2a_task_id`, `a2a_context_id` (follow-up to a question) | `params.message.taskId`, `params.message.contextId` |
| `result` status `done` | `TASK_STATE_COMPLETED`, text from `artifacts[name=result]` |
| `result` status `rejected` | `TASK_STATE_REJECTED` (outside the agent's feature set) |
| `result` status `input_required` | `TASK_STATE_INPUT_REQUIRED` (the agent asked a question) |
| `result` status `failed` / `dead`, retry by the bus | `TASK_STATE_FAILED`, `retryable` in the retry extension metadata |
| record parked (external agent down) | no response at all (connection refused or timeout) |

## 4. Discovery

How each side finds the other, using the A2A discovery patterns:

| Who finds whom | How |
|---|---|
| Anyone -> one agent | Its Agent Card at `/.well-known/agent-card.json` (well-known URI). |
| Core -> add-ons | Add-ons register themselves on start: `POST $CORE_URL/agents/external {"url": ...}` (`src/agents/external/__main__.py`). The UI's Launch does the same. |
| Agent -> agent | The core's registry: `GET /registry?tag=<capability>` or `?skill=<id>` returns the live Agent Cards (`src/ui/registry.py`). Agents declare capability tags with `TAGS` in `agent.py`. |
| Operator -> every agent type | `GET /catalog`: all types, running or not, with cards and instances (the UI's launchers use it). |
| Router -> right agent | The planner reads every card's description and examples (`src/orchestrator/planner/cards.py`). |

## Try it

```
uv run python -m src.main                                   # core; boots email_router
uv run python -m src.agents.external d20 --port 9310        # add-on; registers itself
curl -s 'localhost:8000/registry?tag=email' | python3 -m json.tool
curl -s -X POST localhost:8000/messages -H 'content-type: application/json' -d '{"text":"roll 2d6+3 and email it to billing"}'
```

A macOS notification shows the routed email. To capture your own records like the ones above: `PYTHONPATH=. uv run python scripts/capture_a2a.py` (writes `runtime/capture.json`).
