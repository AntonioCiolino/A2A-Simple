# factory: operations

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `A2A_AUTOSTART` | `1` | Start the core agent types (`src/agents/core/`) at boot. |
| `AGENT_BASE_PORT` | `9100` | First port tried for a managed agent (up to +500). |
| `A2A_DB` | `./a2a.db` | Agents table and the agents' own data. |
| `PLANNER` (and planner settings) | see `src/orchestrator/planner/OPERATIONS.md` | Used by `plan_type`. |

The health interval is 5 s (constructor argument).

## Runtime

Inside the core process. Managed agents bind `127.0.0.1` on ports from `AGENT_BASE_PORT`. Stopping the core stops all managed agents; they come back on the next boot.

## Observability

```
curl -s localhost:8000/agents | python3 -m json.tool        # id, kind, status, port/url, queued work
sqlite3 a2a.db "select kind, ref_id, body from events where kind like 'create_%' order by id desc limit 5"
sqlite3 a2a.db "select body from events where body like '%agent.down%' order by id desc limit 5"
```

The UI's Agents panel shows the same, plus create outcomes.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| `create_failed: no agent type can do this` | The request needs a capability no internal type has | Expected; register an external agent that has it. |
| Agent keeps respawning | Its server crashes or its card fails | Check `agent.down` reasons; run that agent's tests. |
| `no free port for agent` | 500 ports from `AGENT_BASE_PORT` busy | Change `AGENT_BASE_PORT`; stop stale processes. |
| Agent comes back on a new port after reboot | Old port taken by another process | Harmless: the row is updated and routing follows the row. |
| External agent shows down while running | Card probe fails (2 s timeout) or wrong URL | `curl <url>/.well-known/agent-card.json`; re-register the right URL. |

## Scaling

One factory per core process and database. Several instances of one type can exist; which one gets a message is the first match by id (see `docs/TODO.md` on ownership).
