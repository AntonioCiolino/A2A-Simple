# planner: architecture

## Contract

`async plan(text, agent_types: {name: description}, examples: {name: [requests]}) -> list[str]`, at most one name and always a name from `agent_types`.
- `[]`: no type fits. The router dead-letters the request as `no_route`.
- `PlannerUnavailable`: cannot decide now. The router parks the request (no attempt used).
- Each planner may set `last_decision` (a `ContextVar`, so concurrent requests do not mix). The router stores it as a `plan` event, which the dead-letter trace shows.

## Catalog (`cards.py`)

- Built-in types: their cards are built locally from the agent modules (`make_card`), so no network call.
- External agents: the card at each registered URL, cached for 30 s; 1 s fetch timeout. An unreachable card keeps the last good skills; if it was never fetched, the skill names the agent registered with are used, so a down agent stays routable and its messages park.
- Examples are cleaned: non-strings and empties dropped, each cut to 200 characters, at most 8 per type. A type named `none` is ignored, since `none` is the reject option.
- Duplicate type ids merge: first description wins, examples are unioned.

## LayaPlanner

Laya is a local small model that answers structured questions. Variants (`LAYA_VARIANT`):
- **A**: one yes/no (`noul`) question per type; best score must reach `LAYA_THRESHOLD`.
- **B**: one `choice` question over the types plus `none`, with descriptions as criteria.
- **C**: B with each type's examples folded into the question. Laya reads at most 192 tokens of question + options; at 7 types the options fill it and the examples are cut off.
- **D**: C plus a per-type confidence floor calibrated from the examples (leave-one-out).
- **E**: one `choice` question whose options are each type's first 3 examples (description if it has none), plus `none`.
- **ED** (default): E plus D's floors.

## OpenAICompatPlanner

One chat completion with the menu of types, descriptions and examples, and an instruction from `OPENAI_PROMPT`: `strict` (name a type only if it fits) or `best_guess` (closest related type, `none` only if unrelated). The answer's first word must be a type name or `none`; otherwise the first type name mentioned in the answer is used. `<think>` blocks are stripped. For `api.openai.com` it sends `max_completion_tokens` and, for reasoning models (gpt-5*, gpt-6*, o*), the lowest `reasoning_effort` the model allows instead of a temperature.

## CascadePlanner

1. Ask Laya. If it picked a type with confidence >= `CASCADE_FLOOR`, that pick stands.
2. Otherwise (a pick under the floor, any `none`, or Laya unavailable) ask the OpenAI-compatible backup; its answer wins.
3. Backup unavailable: Laya's answer stands if Laya answered; if both are down, `PlannerUnavailable`.

Laya's `none` never stands alone because Laya is often confidently wrong in that direction.

## Dependencies

`httpx`; Laya at `LAYA_URL`; an OpenAI-compatible endpoint; `src/a2a_layer/card.py`; `src/store/db.py` (agents table).
