# Routing eval (Phase 11)

Goal: route more requests correctly with the Laya planner, measured on a labelled set, then pick the default by that measurement.

## Set
`tests/routing_eval/data.py`: 40 held-out utterances (8 per agent type, none of them in the agents' `EXAMPLES`; `tests/test_routing_eval.py` enforces that), 14 negatives that must route to nothing (greetings, off-topic, "paint the moon") and 11 near-miss negatives ("what is the price of gold", "buy me a loaf of bread", "call my mother"). Each agent type has 6 examples (`EXAMPLES` in its package) that the planner sees.

Run (needs Laya on :9931; the data and harness need no network): `uv run python -m tests.routing_eval.run [A B C C-thr D]`.

## Result (live Laya Q8_0, llama-server :9931, 5 agent types, single hop)
| variant | what it asks | held-out accuracy | negatives rejected | near-miss rejected | median latency |
|---|---|---|---|---|---|
| A (old) | one `noul` question per type, global threshold 0.3 | 22/40 (55%) | 14/14 | 11/11 | 106 ms |
| B | one `choice` question, option = type description, plus a `none` option | 31/40 (78%) | 14/14 | 9/11 | 55 ms |
| **C (default)** | B, plus every type's example requests in the question text | **35/40 (88%)** | 14/14 | 9/11 | 61 ms |
| C-thr | C without `none`; reject when `confidence` < 0.5 | 24/40 (60%) | 8/14 | 8/11 | 61 ms |
| D | C, plus a per-type confidence floor calibrated from the examples | 33/40 (82%) | 14/14 | 10/11 | 62 ms |

Single run per variant on one machine; Laya is deterministic for identical input, but the set is small (a miss is 2.5 points). A looks perfect on rejection only because it rejects almost everything it is unsure of.

Findings
- **Default is C.** Highest held-out accuracy with every negative rejected. D buys one more near-miss rejection for two lost hits, so it stays selectable (`LAYA_VARIANT=D`) but is not the default. D's floors are computed on first use (leave-one-out over the examples, 0.8 x lower quartile of the confidence of correct picks); that is one batch of ~30 calls, not counted in the latency.
- **Reject mechanism (open point 2): an explicit `none` option beats a confidence threshold.** C-thr passes only 8/14 negatives and loses accuracy; with `none`, Laya itself says "no agent fits". D shows a confidence floor on top of `none` helps a little on near-misses.
- **Where the examples go matters.** Examples appended to the option descriptions made it worse (52% held-out): Laya truncates long option text to its training token budget (llama.cpp server README). The same examples in the `instructions` text gave 88%. Examples in `state` broke rejection (7/25).
- The `none` wording is fragile. A shorter "No agent fits..." made accuracy fall to 57%; a rewritten `funds` description fell to 75%. Both probes were reverted. Treat prompt wording as part of the model contract and re-run the eval after any change.
- **Known miss: "add 10 to alice"** (the original live failure) still returns no route: Laya gives `none` 0.61 vs `funds` 0.20. "what is the price of bread" and "put 5 dollars into alice's account" now route. Adding a near-duplicate example ("add 20 to bob") did not change this and was removed rather than tuned onto the test.
- Misses of C: add 10 to alice, subtract 12 from carol, deduct 3 from bob (all `funds`), park this task for later, hold: renew passport (`queue_handler`); near-miss accepted: price of gold, price of bitcoin (routed to `grocery_price`).

## Does Laya support training or an examples input? (open point 1)
No. Checked `/Volumes/FastDisk/AI/laya/llama.cpp/tools/server` (`README.md` section "POST /v1/systemone", `server-decision.cpp`) and the logs. The request takes `state`, optional `files`/`images`, and per question `type`, `instructions` and `criteria`; the answer is read from the model's output probabilities (`output_tokens` is always 0). There is no training, tuning, few-shot or examples field, and no endpoint that changes the model. The only adapter mechanism is the generic llama.cpp `--lora` loading at server start, which is not a Laya feature and needs a trained adapter. So "shots" can only travel as text inside `state`, `instructions` or `criteria`; the eval above says `instructions` is the place. Variant E was therefore not built.

## How examples reach the planner (registration through the Agent Card)
1. Each agent type lists `EXAMPLES` in its package (`src/agents/<type>/agent.py`, 5 to 8 strings; optional).
2. `src/a2a_layer/card.py` publishes them in each skill's `examples` (the A2A `AgentSkill` field; `tags` keeps the type name).
3. `src/orchestrator/planner/cards.py` `catalog(conn)` builds the question input per request from those cards: the built-in types' cards, plus the live card (`/.well-known/agent-card.json`, cached 30 s, 1 s timeout) of every registered external agent. An external agent with a new skill id is therefore routable with no planner change. Duplicate skill ids merge (first description, union of examples, max 8, each max 200 chars); malformed examples are dropped; an unreachable card contributes nothing (the router still finds the agent by its stored skills).
4. `LayaPlanner.plan(text, types, examples)` sends one `choice` question. `PlannerUnavailable` (Laya down, timeout, garbage, an unknown label) still parks the request; empty text or zero agents return no route without calling Laya; text is cut at 1000 chars.

Not covered: the factory's own `create_agent` path (used only when no skills are passed) still calls `agent_types()` without examples; multi-step ordering stays deferred.
