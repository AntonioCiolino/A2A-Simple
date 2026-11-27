# Routing eval (Phase 11)
Goal: route more requests correctly with the Laya planner, measured on a labelled set, then pick the default by that measurement.

## Headline
- Default is **ED**: one `choice` question whose options are each agent type's example requests, a `none` option, and per-type confidence floors. Held-out 44/56 (79%), second set 15/15, every plain negative rejected (14/14 and 5/5), near-miss 8/11, 56 ms median.
- **The motivating request "add 10 to alice" is still `no_route` under the default ED.** Laya picks `funds`, but at 0.46, under the funds floor of 0.67. Variant E (ED without the floors) routes it, and E routes all 7 live requests correctly. E lets 2 of 14 plain negatives and 1 of 5 second-set negatives through. Switching is one env var: `LAYA_VARIANT=E`.
- Variant C, the default after round 1, fell from 88% to 46% once the catalog grew from 5 to 7 agent types. The cause is a hard Laya input limit (next section). The round-1 numbers do not hold for the current catalog and are not repeated here.

## Laya's input limit
Laya reads at most **192 tokens of question plus options**. The limit is `modern-bert.decision.max_head_tokens = 192` in `models/Laya-Q8_0.gguf`, and `fill_task_laya` in `llama.cpp/tools/server/server-decision.cpp` applies it. Each option is cut to 49 tokens. If all options together still exceed 176 tokens, they are cut evenly to 176 / n_options each. The question gets whatever is left, and at least 8 tokens. The user text (`state`) is not under this limit. Nothing reports the cut; there is no error.
Measured with the server's `/tokenize` on the current catalog: the 8 options (7 descriptions + `none`) take 193 tokens, so the question keeps 8 tokens. C's examples in the question (299 tokens) never reach the model, so C equals B. With 5 types in round 1 the question kept about 50 tokens, which is why C helped then.
E puts the examples where the budget is shared fairly: each option is that type's first 3 examples (about 20 tokens). As the catalog grows, each option gets 176 / n_options tokens; at 12 types that is about 2 examples per type. By the same arithmetic, past roughly 40 types an option is about 4 tokens and routing by example should stop working (an estimate; the `--pad` runs only went to 12 types). That is the scaling limit of single-question Laya routing.

## Set
`tests/routing_eval/data.py`: 56 held-out utterances (8 per agent type, 7 types), 14 plain negatives that must route to nothing ("paint the moon", greetings, off-topic), and 11 near-miss negatives that may go to the closest agent or nowhere ("what is the price of gold", "buy me a loaf of bread", "call my mother"). `FRESH` is a second set: 15 utterances (3 for each of the 5 original types) and 5 negatives.
The held-out set shares no exact string with any `EXAMPLES` (`tests/test_routing_eval.py` checks this). Several items are close paraphrases of an example ("route a call to sales" vs "route call to sales"), and the set was looked at while choosing prompts and variants. **Held-out accuracy is therefore an upper estimate.** The second set (n=15) is the check, and it is small: one miss is 7 points.
The catalog is the 7 agent types in the working tree at the time of the run (`email_router` and `notifier` included; `funds` has 8 examples). Run with `uv run python -m tests.routing_eval.run [A B C C-thr D E ED]`, add `--fresh` for the second set, and `--pad N` to add N synthetic agent types. The harness needs no network; the variants need Laya on :9931.

## Result: held-out set (live Laya Q8_0, llama-server :9931, 7 types, single hop)
Raw runner output, one run per variant, is saved in `docs/routing-eval-runs/` (the `docs/*.txt` copies are gitignored). The 7-type set includes `notifier`, which is committed with the notifier agent, not with this phase:

| variant | what it asks | held-out accuracy | negatives rejected | near-miss ok | median latency |
|---|---|---|---|---|---|
| A | one `noul` question per type, global threshold 0.3 | 31/56 (55%) | 12/14 (86%) | 7/11 (64%) | 135 ms |
| B | one `choice` question, options = descriptions, plus `none` | 24/56 (43%) | 14/14 (100%) | 6/11 (55%) | 66 ms |
| C | B, plus every type's examples in the question text | 26/56 (46%) | 14/14 (100%) | 6/11 (55%) | 67 ms |
| C-thr | C without `none`; reject when confidence < 0.5 | 39/56 (70%) | 9/14 (64%) | 6/11 (55%) | 67 ms |
| D | C, plus per-type floors calibrated from the examples | 26/56 (46%) | 14/14 (100%) | 6/11 (55%) | 62 ms |
| E | one `choice` question, options = each type's first 3 examples, plus `none` | 46/56 (82%) | 12/14 (86%) | 9/11 (82%) | 57 ms |
| **ED (default)** | E, plus D's per-type floors | **44/56 (79%)** | **14/14 (100%)** | 8/11 (73%) | 56 ms |

## Result: second set (`--fresh`, run once after E and ED were written)

| variant | accuracy | negatives rejected | median latency |
|---|---|---|---|
| B | 9/15 (60%) | 5/5 | 63 ms |
| C | 9/15 (60%) | 5/5 | 63 ms |
| D | 9/15 (60%) | 5/5 | 62 ms |
| E | 15/15 (100%) | 4/5 | 57 ms |
| ED | 15/15 (100%) | 5/5 | 56 ms |

## Larger catalog (`--pad`)
Synthetic types (weather, calendar, music, translate, timer; 8 examples each) added to the 7 real ones:

| variant | +3 types (10) | +5 types (12) |
|---|---|---|
| C | 48/56, negatives 6/14, near-miss 3/11 | 45/56, negatives 4/14, near-miss 1/11 |
| E | 45/56, negatives 10/14, near-miss 6/11 | 46/56, negatives 6/14, near-miss 6/11 |
| ED | 44/56, negatives 10/14, near-miss 7/11 | 46/56, negatives 8/14, near-miss 6/11 |

Accuracy on the real types holds at 79-82% for E and ED. The rejection columns are not comparable to the main table: some plain negatives ("what is the weather today", "translate good night into French", "is it going to snow tomorrow") become valid requests for the padded types. Run once each; misses not inspected one by one.

## Findings
- **Default ED** follows the rule set before the run: best held-out accuracy among variants that reject the negatives. E is 2 utterances more accurate (46 vs 44) but routes 2 plain negatives ("what is the weather today" to `notifier`, "what is 15 times 12" to `boom`). The gap between E and ED is small, and either is defensible.
- **What the gain comes from.** At 7 types, A to B is a loss (55% to 43%). Examples in the question (C) add nothing because they are cut. Examples as the options (E) take accuracy from 43% to 82%. With this catalog, the examples are where the gain comes from, but only when they sit in the options.
- **Reject mechanism (open point 2): an explicit `none` option.** C-thr (no `none`, reject under 0.5) rejects 9/14 negatives. With `none`, B to ED reject 14/14. The floors on top of `none` (ED) remove E's two false accepts and cost two hits.
- **Examples in `state` break rejection.** A probe with the examples after the user text in `state` got 16/56 held-out and 0/14 negatives; before the user text, 32/56 and 3/14. These probes ran from a throwaway script and are not reproducible from the repo.
- **Misses of ED (held-out):** how much for a kilo of cheese, add 10 to alice, subtract 12 from carol, connect this caller with billing (went to `email_router`), park this task for later, hold: renew passport, forward this mail to legal, who handles an email about a broken login, and 4 of 8 `notifier` phrasings. Near-miss: buy me a loaf of bread, call my mother, how do I open a bank account (no route where the closest agent was expected).
- **D's floors** are 0.8 x the lower quartile of the confidence Laya gives each type's own examples, each with that example left out. They are computed once per catalog (one batch of ~50 calls) and not counted in the latency. On this catalog: funds 0.67, grocery_price 0.77, boom 0.74, notifier 0.43, route_call 0.39, email_router and queue_handler 0.0.

## Live run of the original 7 requests
`UI_PORT=8011 RR_SECTION=c scripts/real_run_phases_7_10.sh` (core on a fresh DB, `PLANNER=laya`, external `funds` agent up), run once with each variant:

| request | ED (default) | E |
|---|---|---|
| price of milk | milk costs $1.20 | milk costs $1.20 |
| how much does a litre of milk cost | milk costs $1.20 | milk costs $1.20 |
| what is the price of bread | bread costs $2.50 | bread costs $2.50 |
| add 10 to alice | **dead: no_route** | alice balance is 10.00 |
| put 5 dollars into alice's account | alice balance is 5.00 | alice balance is 15.00 |
| route call to sales | call routed to sales | call routed to sales |
| paint the moon | dead: no_route (correct) | dead: no_route (correct) |

ED: 6/7. E: 7/7. Before Phase 11: 4/7.

These 7 requests are mostly verbatim or near-verbatim agent `EXAMPLES` ("price of milk", "route call to sales"). They show the pipeline works end to end, not routing accuracy; the held-out tables measure that.

## Does Laya support training or an examples input? (open point 1)
No. Checked `/Volumes/FastDisk/AI/laya/llama.cpp/tools/server` (`README.md` section "POST /v1/systemone", `server-decision.cpp`) and the logs. A request takes `state`, optional `files`/`images`, and per question `type`, `instructions` and `criteria`. The answer is read from the model's output probabilities. There is no training, tuning, few-shot or examples field, and no endpoint that changes the model. The only adapter mechanism is the generic llama.cpp `--lora` flag at server start, which needs a trained adapter and is not a Laya feature. So examples can only travel as text in `state`, `instructions` or `criteria`. Only `criteria` (the options) works at 7 types. The variant named E here is "examples as options", not training.

## How examples reach the planner (registration through the Agent Card)
1. Each agent type lists `EXAMPLES` in its package (`src/agents/<type>/agent.py`, 5 to 8 strings; optional).
2. `src/a2a_layer/card.py` publishes them in each skill's `examples` (the A2A `AgentSkill` field; `tags` carries the type name).
3. `src/orchestrator/planner/cards.py` `catalog(conn)` builds the question input per request: the built-in types' cards, plus the live card (`/.well-known/agent-card.json`, cached 30 s, 1 s timeout) of each registered external agent. An external agent with a new skill id is routable with no planner change. A skill id `none` is dropped (it is the reject option). Duplicate skill ids merge (first description, union of examples, max 8, each max 200 characters). Malformed examples are dropped.
4. When an external card cannot be fetched, the last good skills stay. If the card was never fetched, the skill names the agent registered with are used (no examples). Either way a down agent's type stays in the question, the router picks it, and the message parks until the agent is back.
5. `LayaPlanner.plan(text, types, examples)` sends one `choice` question. `PlannerUnavailable` (Laya down, timeout, garbage, unknown label) still parks the request. Empty text or zero agents return no route without calling Laya. Text is cut at 1000 characters.
Not covered: multi-step ordering stays deferred.
