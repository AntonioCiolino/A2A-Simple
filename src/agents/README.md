# Agents

Each agent type is its own small project: one folder with its code, its tests and its documentation. It can be built, tested, run and reviewed without the rest of the system.

| Folder | Who starts it |
|---|---|
| `core/<type>/` | **Core agents**: services other agents rely on (`email_router`, `notifier`). The factory starts one of each at boot, inside the core process (`A2A_AUTOSTART=0` skips). |
| `internal/<type>/` | **Managed agents**: demo skills (`grocery_price`, `route_call`, `funds`, `queue_handler`, `boom`). The factory starts one inside the core the first time a request needs it. |
| `external/<type>/` | Add-ons (`d20`). Only an operator starts them, as their own process (UI: Agents > Launch an add-on); the core learns about them from their Agent Card. |

## What every agent folder contains

| File | Purpose |
|---|---|
| `agent.py` | `NAME`, `DESCRIPTION`, `EXAMPLES` and `async def run(input: str) -> str`; optional `TAGS` (capabilities in the Agent Card that other agents discover with `GET /registry?tag=`). |
| `__init__.py` | Re-exports `NAME, DESCRIPTION, EXAMPLES, run`. |
| `README.md` | What it does, how to run it, how to test it, example requests and replies. |
| `ARCHITECTURE.md` | Input grammar, decision logic, how outcomes map to A2A task states, state and dependencies. |
| `OPERATIONS.md` | Configuration, deployment, health check, observability, failure modes and runbook, scaling. |
| `SECURITY.md` | Data handled, trust boundaries, input limits, threats and mitigations, gaps before production. |
| `tests/` | Unit tests of `run()` and the A2A contract over a real process. |

`tests/agents/test_registry.py` fails if a folder is missing any of these.

## Enumerating and starting agents

- `GET /catalog` lists every agent type (core and add-on), running or not, with its card and its instances.
- UI, Agents panel: **Start an agent** (core and managed types, started by the factory inside the core; or plan one from a goal) and **Launch an add-on** (add-on types, started as their own process on a port). Every agent can be deleted.

## Discovery

- An add-on started with `uv run python -m src.agents.external <type> --port N` registers itself with the core (`POST $CORE_URL/agents/external`), retrying for about a minute while the core is down. `--no-register` or `A2A_REGISTER=0` skips it.
- Agents find each other through the core's registry: `GET /registry?tag=email` returns the live Agent Cards with that tag. d20 finds `email_router` this way, and `email_router` finds `notifier` (tag `notify`). `src/agents/peers.py` holds that find-and-call helper.
- See [../../docs/A2A-AND-THE-BUS.md](../../docs/A2A-AND-THE-BUS.md) for the real A2A messages of d20 calling `email_router`.

## Testing one agent

```
uv run pytest src/agents/internal/funds        # one agent
uv run pytest src/agents                       # every agent
```

`src/agents/testkit.py` is the shared test kit. It does not import the bus, orchestrator or UI.
- `run(agent, text)` calls the skill directly.
- `serve(agent, db_path, env)` starts the agent as a real A2A process on a free port (with `NOTIFY_DESKTOP=0` and `A2A_REGISTER=0`).
- `check_contract(agent, db_path, sample, status)` checks the exports, the Agent Card (skill, description, examples, retry extension), that `sample` ends in `status`, and that a duplicate message id is answered from the stored result instead of running twice.

`src/agents/conftest.py` gives every test a private database (`db_path`).

## How a skill ends (shared by all agents)

| `run()` | A2A task state |
|---|---|
| returns text | `completed`, the text as the `result` artifact |
| raises `Rejected` | `rejected`: outside the agent's feature set, a normal reply |
| raises `NeedsInput` | `input_required`; the answer continues the same task. A second unhelpful answer becomes `rejected`. |
| raises `AgentError(retryable=...)` | `failed`, with the retry extension metadata `{"retryable": bool}` |
| any other exception | `failed`, not retryable |

The A2A server (`src/a2a_layer/server.py`) stores each result by message id in the `results` table, so a redelivered message returns the stored result and the skill runs once.

## Adding an agent

Copy the folder of the closest existing agent, rename it, change `agent.py`, then rewrite all four documents and the tests. Run `uv run pytest src/agents/<home>/<type> tests/agents`.
