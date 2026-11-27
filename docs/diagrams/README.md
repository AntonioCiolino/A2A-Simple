# System diagrams

Mermaid sources live next to this file as `NN-name.mmd`; this page is generated from them by `build.py` (do not edit it by hand).
GitHub, VS Code and Kiro render the blocks below. `uv run python docs/diagrams/build.py --svg` also writes `svg/*.svg` for slides (gitignored: generated locally).

The orchestrator's two LangGraphs (router, delivery) are drawn from the code itself in [../orchestrator-graph.md](../orchestrator-graph.md).

## Contents

1. [A2A Simple - system context](#01-system-context) (`01-system-context.mmd`)
2. [Bus topics - who publishes, who consumes](#02-bus-topics) (`02-bus-topics.mmd`)
3. [A request end to end - "price of milk" when no agent exists yet](#03-request-sequence) (`03-request-sequence.mmd`)
4. [Multi-turn - input_required continues the same A2A task](#04-multi-turn-sequence) (`04-multi-turn-sequence.mmd`)
5. [Agent to agent - d20 emails its roll; email_router notifies through the notifier](#05-agent-to-agent-sequence) (`05-agent-to-agent-sequence.mmd`)
6. [Bus message states (the single source of truth)](#06-bus-message-states) (`06-bus-message-states.mmd`)
7. [How an agent's run() ends, as A2A task states and bus outcomes](#07-a2a-task-states) (`07-a2a-task-states.mmd`)
8. [Routing - the cascade planner (PLANNER=cascade)](#08-planner-cascade) (`08-planner-cascade.mmd`)
9. [External agent lifecycle (outside the core's supervision)](#09-external-agent-lifecycle) (`09-external-agent-lifecycle.mmd`)
10. [One agent = one project (src/agents/<internal|external>/<type>/)](#10-agent-project) (`10-agent-project.mmd`)

<a id="01-system-context"></a>
## A2A Simple - system context

Source: [`01-system-context.mmd`](01-system-context.mmd)

```mermaid
---
title: A2A Simple - system context
---
flowchart LR
    user([User]) -->|HTTP + SSE| ui

    subgraph core["Core process (uv run python -m src.main)"]
        ui["ui.app<br/>FastAPI + D3 graph"]
        bus[("Message bus<br/>SQLite (default) | Redis Streams")]
        subgraph orch["Orchestrator (LangGraph)"]
            router["router<br/>request.new"]
            delivery["delivery<br/>work.*"]
            planner{{"planner<br/>cascade: Laya then OpenAI"}}
        end
        factory["factory<br/>starts managed agents"]
        subgraph coreag["Core agents (started at boot)"]
            m6[email_router]
            m7[notifier]
        end
        subgraph managed["Managed agents (started on demand)"]
            m1[grocery_price]
            m2[route_call]
            m3[funds]
            m4[queue_handler]
            m5[boom]
        end
        store[("SQLite a2a.db<br/>agents, events, results,<br/>funds, queue_items")]
    end

    subgraph ext["Add-ons (own processes)"]
        d20[d20]
    end

    laya(["Laya<br/>local classifier"])
    openai(["OpenAI API"])
    mac(["macOS<br/>Notification Center"])

    ui <--> bus
    router <--> bus
    delivery <--> bus
    factory <--> bus
    router --> planner
    planner --> laya
    planner -.->|unsure or none| openai
    factory -->|spawn at boot| coreag
    factory -->|spawn on demand| managed
    delivery -->|A2A JSON-RPC| managed
    delivery -->|A2A JSON-RPC| coreag
    delivery -->|A2A JSON-RPC| ext
    d20 -.->|"register on start; GET /registry?tag=email"| ui
    d20 -->|A2A: email the roll| m6
    m6 -->|"A2A: notify (tag notify)"| m7
    m7 -->|osascript| mac
    bus -.-|SQLite backend| store
    factory -.->|agents table| store
    m3 -.-> store
    m4 -.-> store

    classDef extc fill:#fff4e0,stroke:#d98e04
    classDef svc fill:#eef4ff,stroke:#3b6fd8
    class d20 extc
    class laya,openai,mac svc
```

<a id="02-bus-topics"></a>
## Bus topics - who publishes, who consumes

Source: [`02-bus-topics.mmd`](02-bus-topics.mmd)

```mermaid
---
title: Bus topics - who publishes, who consumes
---
flowchart LR
    ui[ui.app]
    router[orchestrator.router]
    delivery[orchestrator.delivery]
    factory[factory]

    t1[/"request.new<br/>{message_id, text, reply_to?}"/]
    t2[/"work.&lt;agent_id&gt;<br/>{message_id, task_id, text, a2a_task_id?, a2a_context_id?}"/]
    t3[/"factory.create<br/>{goal_prompt, request_id, skills?}"/]
    t4[/"result.&lt;task_id&gt;<br/>{message_id, status, text}"/]
    t5[/"agent.up / agent.down"/]
    t6[/"event.* (incl. event.orchestrator.step)"/]

    ui -->|publish| t1 -->|consume group router| router
    router -->|publish| t2 -->|consume group delivery| delivery
    router -->|publish, first attempt only| t3
    ui -->|publish: Create agent| t3
    t3 -->|consume group factory| factory
    delivery -->|publish| t4 -->|consume group ui| ui
    factory -->|publish| t5
    router -.->|publish| t6
    delivery -.->|publish| t6
    t5 -.-> ui
    t6 -.->|SSE| ui
```

<a id="03-request-sequence"></a>
## A request end to end - "price of milk" when no agent exists yet

Source: [`03-request-sequence.mmd`](03-request-sequence.mmd)

```mermaid
---
title: A request end to end - "price of milk" when no agent exists yet
---
sequenceDiagram
    autonumber
    actor U as User
    participant UI as ui.app
    participant B as Bus
    participant R as router
    participant P as planner (Laya, OpenAI)
    participant F as factory
    participant D as delivery
    participant A as grocery_price agent

    U->>UI: POST /messages "price of milk"
    UI->>B: publish request.new (stored before return)
    B->>R: deliver (group router)
    R->>P: plan(text, descriptions + examples from Agent Cards)
    P-->>R: grocery_price
    R->>R: match: no live grocery_price agent
    R->>B: publish factory.create
    R-->>B: nack no_route (retryable): redelivered with backoff
    B->>F: deliver factory.create
    F->>A: spawn uvicorn A2A server on a free port
    F->>B: publish agent.up
    B->>R: redeliver request.new
    R->>P: plan
    P-->>R: grocery_price
    R->>R: match: grocery_price agent is up
    R->>B: publish work.<agent_id>, ack request.new
    B->>D: deliver (group delivery)
    D->>A: A2A SendMessage (message_id = idempotency key)
    A-->>D: Task COMPLETED, artifact "milk costs $1.20"
    D->>B: publish result.<task_id> {status: done}, ack work
    B->>UI: deliver result.* (group ui)
    UI-->>U: SSE: reply shown above the composer
```

<a id="04-multi-turn-sequence"></a>
## Multi-turn - input_required continues the same A2A task

Source: [`04-multi-turn-sequence.mmd`](04-multi-turn-sequence.mmd)

```mermaid
---
title: Multi-turn - input_required continues the same A2A task
---
sequenceDiagram
    autonumber
    actor U as User
    participant UI as ui.app
    participant B as Bus
    participant R as router
    participant D as delivery
    participant A as route_call agent

    U->>UI: "call my mother"
    UI->>B: request.new
    B->>R: plan + match -> route_call
    R->>B: work.<agent_id>
    B->>D: deliver
    D->>A: A2A SendMessage
    A-->>D: Task INPUT_REQUIRED "Which destination: sales, support, billing?"
    D->>D: store conversation (agent_id, task_id, context_id)
    D->>B: result {status: input_required}
    B->>UI: question shown with Reply
    U->>UI: Reply "billing" (reply_to = first message id)
    UI->>B: request.new {reply_to}
    B->>R: plan step skips the planner: same agent as the conversation
    R->>B: work.<agent_id> {a2a_task_id, a2a_context_id}
    B->>D: deliver
    D->>A: A2A SendMessage on the same taskId / contextId
    A-->>D: Task COMPLETED "call routed to billing (+1-555-0102)"
    D->>B: result {status: done}
    B->>UI: reply shown
    Note over A: A second answer without a destination ends the task as REJECTED (no endless questions)
```

<a id="05-agent-to-agent-sequence"></a>
## Agent to agent - d20 emails its roll; email_router notifies through the notifier

Source: [`05-agent-to-agent-sequence.mmd`](05-agent-to-agent-sequence.mmd)

```mermaid
---
title: Agent to agent - d20 emails its roll; email_router notifies through the notifier
---
sequenceDiagram
    autonumber
    participant D as delivery (core)
    participant DICE as d20 add-on (own process)
    participant REG as core registry (GET /registry)
    participant MAIL as email_router (core agent)
    participant NTF as notifier (core agent)
    participant OS as macOS Notification Center
    D->>DICE: A2A SendMessage "roll 2d6+3 and email it to sales" (caller: orchestrator)
    DICE->>DICE: roll the text before "email": 2d6+3 = 12
    DICE->>REG: GET /registry?tag=email
    REG-->>DICE: Agent Card of email_router (URL http://127.0.0.1:<port>)
    DICE->>MAIL: A2A SendMessage 'email to sales {"from": "d20", "body": "2d6+3 ... = 12"}' (caller: d20)
    MAIL->>MAIL: parse envelope, pick team: sales
    MAIL->>REG: GET /registry?tag=notify
    REG-->>MAIL: Agent Card of notifier
    MAIL->>NTF: A2A SendMessage '{"title": "Email to sales from d20", "body": "2d6+3 ... = 12"}' (caller: email_router)
    NTF->>OS: osascript display notification (texts passed as argv)
    NTF-->>MAIL: Task COMPLETED "notification shown: ..."
    MAIL-->>DICE: Task COMPLETED "email routed to sales ... (notified)"
    DICE-->>D: Task COMPLETED "roll" + "email: ..."
    Note over DICE,NTF: each agent's A2A server records an a2a event (caller, phase, state): the UI graph draws these calls agent to agent
    alt a peer is down or asks a question
        MAIL--xDICE: unreachable / INPUT_REQUIRED
        DICE-->>D: Task COMPLETED with the roll + "email not sent (status)"
    end
```

<a id="06-bus-message-states"></a>
## Bus message states (the single source of truth)

Source: [`06-bus-message-states.mmd`](06-bus-message-states.mmd)

```mermaid
---
title: Bus message states (the single source of truth)
---
stateDiagram-v2
    [*] --> pending: publish (stored before it returns)
    pending --> in_flight: consumer takes it
    in_flight --> done: ack
    in_flight --> pending: nack retryable<br/>attempts + 1, backoff = BACKOFF_BASE * 2^attempts
    in_flight --> pending: visibility timeout (consumer died)
    in_flight --> parked: park (external agent down, planner down)<br/>no attempt consumed
    parked --> in_flight: park timer (EXTERNAL_PARK_RETRY) probes again
    parked --> dead: park TTL expired (EXTERNAL_PARK_TTL)
    in_flight --> dead: nack fatal, or attempts >= MAX_RETRIES
    dead --> pending: Replay (UI / API)
    dead --> [*]: Delete
    done --> [*]
    note right of parked
        Stored as pending with a later not_before.
        Shown as a separate state here for clarity.
    end note
    note right of in_flight
        On reboot every in_flight message is reset to pending.
    end note
```

<a id="07-a2a-task-states"></a>
## How an agent's run() ends, as A2A task states and bus outcomes

Source: [`07-a2a-task-states.mmd`](07-a2a-task-states.mmd)

```mermaid
---
title: How an agent's run() ends, as A2A task states and bus outcomes
---
flowchart LR
    run["run(input) in agent.py"]
    run -->|returns text| C["TASK_STATE_COMPLETED<br/>artifact 'result'"]
    run -->|raises Rejected| RJ["TASK_STATE_REJECTED<br/>outside its feature set"]
    run -->|raises NeedsInput| IR["TASK_STATE_INPUT_REQUIRED<br/>question in status message"]
    run -->|raises AgentError| FL["TASK_STATE_FAILED<br/>retry extension: {retryable: bool}"]
    net["transport error / timeout"] --> UN["no task: unreachable"]

    C --> done["result done, ack"]
    RJ --> answer["result rejected: an answer, acked, never a dead letter"]
    IR --> ask["result input_required: UI Reply continues the same task"]
    IR -->|second unhelpful answer| RJ
    FL -->|retryable| retry["nack: retry with backoff, then dead letter"]
    FL -->|fatal| dead["dead letter"]
    UN -->|managed agent| retry
    UN -->|external agent| park["parked until the agent is back"]
```

<a id="08-planner-cascade"></a>
## Routing - the cascade planner (PLANNER=cascade)

Source: [`08-planner-cascade.mmd`](08-planner-cascade.mmd)

```mermaid
---
title: Routing - the cascade planner (PLANNER=cascade)
---
flowchart TD
    req["request text"] --> cat["catalog(): agent types, descriptions, EXAMPLES<br/>from live Agent Cards (external cards cached 30 s)"]
    cat --> laya{"Laya<br/>choice question incl. 'none'"}
    laya -->|"picked a type, confidence >= CASCADE_FLOOR (0.7)"| use["use Laya's type"]
    laya -->|"picked a type below the floor"| oai{"OpenAI-compatible model<br/>OPENAI_PROMPT strict | best_guess"}
    laya -->|"'none' (never trusted alone)"| oai
    laya -->|unreachable| oai
    oai -->|type| use2["use OpenAI's type"]
    oai -->|none| noroute["dead letter: no_route"]
    oai -->|"unreachable, Laya answered"| stands["Laya's answer stands<br/>(a type, or none = no_route)"]
    stands --> match
    oai -->|"unreachable, Laya down too"| parkp["park the request on the bus<br/>(PLANNER_PARK_RETRY), never dead"]
    use --> match["match: live agent of that type?"]
    use2 --> match
    match -->|yes| dispatch["publish work.&lt;agent_id&gt;"]
    match -->|no| create["publish factory.create, retry until agent.up"]
    plan_event[("events kind=plan:<br/>per-option probabilities, chosen type")]
    laya -.-> plan_event
    oai -.-> plan_event
```

<a id="09-external-agent-lifecycle"></a>
## External agent lifecycle (outside the core's supervision)

Source: [`09-external-agent-lifecycle.mmd`](09-external-agent-lifecycle.mmd)

```mermaid
---
title: External agent lifecycle (outside the core's supervision)
---
stateDiagram-v2
    [*] --> running: CLI python -m src.agents.external type --port N<br/>or UI Launch (own process group, runtime/ pidfile + log)
    running --> registered: the add-on POSTs its own URL to CORE_URL /agents/external<br/>(retries while the core is down; UI Launch does the same)<br/>core reads and validates the Agent Card
    registered --> routable: card skills + EXAMPLES join the planner catalog;<br/>card listed in GET /registry for other agents
    routable --> down: process stops (Stop, crash, kill)
    down --> routable: process back on the same URL
    note right of down
        work.<agent_id> messages park:
        no attempts consumed, released by the park timer,
        dead only on park TTL expiry.
    end note
    routable --> [*]: DELETE /agents/external/{id}
    down --> [*]: DELETE /agents/external/{id}
```

<a id="10-agent-project"></a>
## One agent = one project (src/agents/<internal|external>/<type>/)

Source: [`10-agent-project.mmd`](10-agent-project.mmd)

```mermaid
---
title: One agent = one project (src/agents/<internal|external>/<type>/)
---
flowchart LR
    subgraph pkg["agent folder"]
        agent["agent.py<br/>NAME, DESCRIPTION, EXAMPLES, run()"]
        init["__init__.py<br/>re-exports"]
        docs["README.md, ARCHITECTURE.md,<br/>OPERATIONS.md, SECURITY.md"]
        tests["tests/test_type.py<br/>unit + A2A contract"]
    end
    server["a2a_layer/server.py<br/>Agent Card + executor + idempotency"]
    runner["agents/external/__main__.py<br/>own process"]
    factory["factory<br/>in core process (internal only)"]
    kit["agents/testkit.py<br/>run, serve, check_contract"]
    reg["tests/agents/test_registry.py<br/>enforces docs + contract test"]

    agent --> server
    runner --> server
    factory --> server
    tests --> kit
    kit -->|starts| runner
    reg -.->|checks| pkg
```
