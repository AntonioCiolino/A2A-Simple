# factory: security

## Trust boundaries

- Inputs: `factory.create` messages (from the router, or from the UI's `POST /agents` with a free-text goal) and the agents table.
- The factory only starts code that is already in the repository (`src/agents/internal/`). A goal cannot make it load or run new code: the planner can only name existing internal types.
- Managed agents bind to `127.0.0.1`.

## Threats and mitigations

| Threat | Mitigation |
|---|---|
| Code execution through a crafted goal | Only registered internal types can start; the goal is just text for the planner and the card description. |
| Resource exhaustion by many creates | UI creates reuse a live agent of the planned type; router creates happen once per request. No hard cap. |
| A stale or hostile process on an agent port | Port is bound by the factory itself before the server starts; a taken port means a different port. |
| Health probe pointed at an arbitrary URL | Probes only URLs already in the agents table. |

## Gaps before production

- Cap the number of agents per type and in total.
- Run agents in separate processes or containers with their own limits, instead of the core's event loop.
- Authenticate `POST /agents` (see `src/ui/SECURITY.md`).
