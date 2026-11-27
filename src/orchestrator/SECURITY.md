# orchestrator: security

## Trust boundaries

- Input: request text from the UI via the bus. It is untrusted user text and goes to the planner (Laya, OpenAI) and to one agent.
- Output: A2A calls to agent URLs taken from the `agents` table. Whoever can register an external agent decides where requests go.
- Planner calls leave the machine when the OpenAI backup is used (see [planner/SECURITY.md](planner/SECURITY.md)).

## Data handled

Request text, agent replies, A2A task and context ids, plan decisions. Stored in `events` and `results`.

## Controls

| Concern | Control |
|---|---|
| A request steering the router by prompt injection | The planner's answer must be one of the catalog's type names or `none`; anything else is treated as no route. The worst case is a wrong agent, never arbitrary actions. |
| Duplicate effects | Message-id idempotency in delivery (`delivery:<id>`) and in the agent server. |
| A reply hijacking another user's conversation | None: `reply_to` is any message id. Fine for a single-user demo only. |
| Unbounded waiting | Park TTL for external agents; `MAX_RETRIES` for the factory wait. |

## Gaps before production

- Tie `reply_to` and conversations to the caller's identity.
- Allow-list which agent URLs may be registered, and authenticate agents (see `src/a2a_layer/SECURITY.md`).
- Redact sensitive text before it is sent to an external planner.
