"""Routing eval: `uv run python -m tests.routing_eval.run [A B C D ...]` (or `oai:<model>`, e.g. `oai:qwen2.5:7b`, for an OpenAI-compatible model on OPENAI_BASE_URL) (add --fresh for the untouched second set; needs Laya on :9931; the data module needs nothing).
Variants: A B C D as in src/orchestrator/planner/laya.py, plus C-thr (C without the "none" option, rejecting on confidence)."""
import asyncio
import statistics
import sys
import time
from src import config
from src.orchestrator.planner import CascadePlanner, LayaPlanner, OpenAICompatPlanner, agent_types
from src.orchestrator.planner.base import last_decision
from src.agents import all_agent_types
from .data import FRESH, FRESH_NEGATIVES, HELD_OUT, NEAR_MISS, NEGATIVES
def build(name):
    if name.startswith("cascade"):  # cascade[:floor], backup = OPENAI_MODEL
        config.PLANNER_TIMEOUT = max(config.PLANNER_TIMEOUT, 120)
        return CascadePlanner(LayaPlanner(variant="C"), OpenAICompatPlanner(), float(name.split(":")[1]) if ":" in name else None)
    if name.startswith(("oai:", "guess:")):  # guess:<model> = the best_guess prompt
        config.PLANNER_TIMEOUT = max(config.PLANNER_TIMEOUT, 120)  # first call loads the model
        kind, model = name.split(":", 1)
        return OpenAICompatPlanner(model, "best_guess" if kind == "guess" else "strict")
    return LayaPlanner(variant=name[0], none_label="thr" not in name, threshold=0.5)
async def evaluate(name, types, examples, fresh=False):
    held, negs = (FRESH, [("negatives", FRESH_NEGATIVES)]) if fresh else (HELD_OUT, [("negatives", NEGATIVES)])
    p, times, wrong, escalated = build(name), [], [], []
    async def ask(text):
        t = time.perf_counter()
        r = await p.plan(text, types, examples)
        times.append(time.perf_counter() - t)
        d = last_decision.get() or {}
        if d.get("decided_by") == "openai":
            escalated.append(text)
        return r
    if name.startswith(("oai:", "guess:")):
        await p.plan("warm up", types, examples)  # model load is not per-request latency
    if name.startswith("D"):
        await p.plan("warm up", types, examples)  # calibration happens once, not part of per-request latency
        times.clear()
    pos = [(u, t) for t, us in held.items() for u in us]
    hits = 0
    for u, t in pos:
        r = await ask(u)
        hits += r == [t]
        if r != [t]:
            wrong.append((u, t, r))
    rej = {}
    for label, group in negs:
        ok = 0
        for u in group:
            r = await ask(u)
            ok += r == []
            if r:
                wrong.append((u, "-", r))
        rej[label] = (ok, len(group))
    if not fresh:  # closest agent (or, where marked, no route) is accepted
        ok = 0
        for u, accept in NEAR_MISS.items():
            r = await ask(u)
            good = (r[0] if r else None) in accept
            ok += good
            if not good:
                wrong.append((u, sorted(accept, key=str), r))
        rej["near-miss"] = (ok, len(NEAR_MISS))
    return {"name": name, "acc": (hits, len(pos)), **{k: v for k, v in rej.items()}, "ms": statistics.median(times) * 1000, "wrong": wrong, "escalated": len(escalated), "asked": len(times)}
async def main(names, fresh=False):
    mods = all_agent_types()
    types = {m.NAME: m.DESCRIPTION for m in mods}
    examples = {m.NAME: list(getattr(m, "EXAMPLES", [])) for m in mods}
    print("| variant | held-out accuracy | negatives rejected | near-miss ok | median latency |\n|---|---|---|---|---|")
    for n in names:
        r = await evaluate(n, types, examples, fresh)
        f = lambda k: f"{r[k][0]}/{r[k][1]} ({r[k][0] / r[k][1]:.0%})"
        esc = f" ({r['escalated']}/{r['asked']} sent to OpenAI)" if n.startswith("cascade") else ""
        print(f"| {n}{esc} | {f('acc')} | {f('negatives')} | {f('near-miss') if 'near-miss' in r else '-'} | {r['ms']:.0f} ms |")
        for w in r["wrong"]:
            print(f"    miss {n}: {w}", file=sys.stderr)
if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--fresh"]  # --fresh: the untouched second set (FRESH), run once
    asyncio.run(main(args or ["A", "B", "C", "C-thr", "D"], "--fresh" in sys.argv))
