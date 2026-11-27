"""Routing eval: `uv run python -m tests.routing_eval.run [A B C D ...]` (add --fresh for the untouched second set; needs Laya on :9931; the data module needs nothing).
Variants: A B C D as in src/orchestrator/planner/laya.py, plus C-thr (C without the "none" option, rejecting on confidence)."""
import asyncio
import statistics
import sys
import time
from src.orchestrator.planner import LayaPlanner, agent_types
from src.agents import all_agent_types
from .data import FRESH, FRESH_NEGATIVES, HELD_OUT, NEAR_MISS, NEGATIVES
def build(name):
    return LayaPlanner(variant=name[0], none_label="thr" not in name, threshold=0.5)
async def evaluate(name, types, examples, fresh=False):
    held, negs = (FRESH, [("negatives", FRESH_NEGATIVES)]) if fresh else (HELD_OUT, [("negatives", NEGATIVES), ("near-miss", NEAR_MISS)])
    p, times, wrong = build(name), [], []
    async def ask(text):
        t = time.perf_counter()
        r = await p.plan(text, types, examples)
        times.append(time.perf_counter() - t)
        return r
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
    return {"name": name, "acc": (hits, len(pos)), **{k: v for k, v in rej.items()}, "ms": statistics.median(times) * 1000, "wrong": wrong}
async def main(names, fresh=False):
    mods = all_agent_types()
    types = {m.NAME: m.DESCRIPTION for m in mods}
    examples = {m.NAME: list(getattr(m, "EXAMPLES", [])) for m in mods}
    print("| variant | held-out accuracy | negatives rejected | near-miss rejected | median latency |\n|---|---|---|---|---|")
    for n in names:
        r = await evaluate(n, types, examples, fresh)
        f = lambda k: f"{r[k][0]}/{r[k][1]} ({r[k][0] / r[k][1]:.0%})"
        print(f"| {n} | {f('acc')} | {f('negatives')} | {f('near-miss') if 'near-miss' in r else '-'} | {r['ms']:.0f} ms |")
        for w in r["wrong"]:
            print(f"    miss {n}: {w}", file=sys.stderr)
if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--fresh"]  # --fresh: the untouched second set (FRESH), run once
    asyncio.run(main(args or ["A", "B", "C", "C-thr", "D"], "--fresh" in sys.argv))
