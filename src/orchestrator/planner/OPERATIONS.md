# planner: operations

## Configuration

Settings come from the environment, or a gitignored `.env` at the repo root (the real environment wins; tests never read `.env`).

| Variable | Default | Meaning |
|---|---|---|
| `PLANNER` | `laya` | `laya`, `openai`, `cascade` or `stub`. |
| `CASCADE_FLOOR` | `0.8` | Cascade: Laya's pick stands at this confidence or above. |
| `PLANNER_TIMEOUT` | `10` | Seconds per planner HTTP call. |
| `LAYA_URL` | `http://127.0.0.1:9931/v1/systemone` | Laya endpoint. |
| `LAYA_VARIANT` | `ED` | A, B, C, D, E or ED. |
| `LAYA_THRESHOLD` | `0.3` | Variant A only. |
| `OPENAI_BASE_URL` | `http://127.0.0.1:11434/v1` | Any OpenAI-compatible API (default: local Ollama). |
| `OPENAI_MODEL` | `qwen2.5:3b` | Model name. |
| `OPENAI_API_KEY` | `none` | Secret: keep it in `.env` or a vault, never in code or logs. |
| `OPENAI_PROMPT` | `strict` | `strict` or `best_guess`. |
| `OPENAI_REASONING_EFFORT` | empty | Reasoning models only; empty = the lowest the model allows. |
| `PLANNER_STUB_RULES` | `{}` | `stub` only: JSON `{substring: type}`. |

## Health

- Laya: `curl -s $LAYA_URL` should answer (any HTTP response means it is up).
- OpenAI: a 401 means a bad key, a 404 a wrong model or base URL; both make the planner unavailable and requests park.

## Observability

```
sqlite3 a2a.db "select body from events where kind='plan' order by id desc limit 3"
```
Shows Laya's per-option probabilities, the floor, whether it escalated and why, the backup model and the final choice. `planner_unavailable` events show outages.

## Failure modes and runbook

| Symptom | Cause | Action |
|---|---|---|
| Requests park, `planner_unavailable` events | Laya down, or both planners down in cascade | Start Laya; check the OpenAI key and base URL. Parked requests resume automatically. |
| Many `no_route` dead letters | Strict prompt, or examples do not cover the phrasing | Try `OPENAI_PROMPT=best_guess`; check the request against the routing eval. |
| An external agent is never chosen, or only by name | Its card was never reachable, so only its registered skill names (no examples) are offered | Check the agent is up; wait 30 s. |
| Slow routing | Every request escalates to OpenAI | Check Laya's confidence in `plan` events; adjust `CASCADE_FLOOR`. |
| Answers vary between runs | Reasoning models only allow the default temperature | Expected; measure with the routing eval rather than single requests. |

## Cost

Laya runs locally and is free. With `cascade`, only escalated requests call OpenAI (in the last eval about half). With `openai`, every request does.
