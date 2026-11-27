"""Laya /v1/systemone. `state` = user text. Variants (docs/routing-eval.md):
A one `noul` question per type + one global threshold; B one `choice` question, criteria = descriptions;
C = B with each type's example requests folded into the question text; D = C + a per-type confidence floor
calibrated from the examples (leave-one-out, so an example never vouches for itself); E = one `choice` question whose options ARE
each type's first OPTION_EXAMPLES example requests (the description only for a type without examples); ED = E + D's floor.
Laya reads at most 192 tokens of question + options (GGUF max_head_tokens, server-decision.cpp fill_task_laya): options are cut
evenly to fit and the question gets what is left. At 7 types the descriptions alone fill it, so C's examples never reach the model.
The `choice` variants add a "none" option: picking it, or a confidence under the floor, means no agent fits."""
import asyncio
import statistics
from src import config
from .base import Planner, PlannerUnavailable, last_decision, post_json
NONE = "none"
NONE_DESC = "Anything else: greetings, chit-chat, general knowledge, or a request none of the other agents can do."
NONE_SHORT = "anything else: greetings, chit-chat, general knowledge"  # E: same register as the example options
MAX_TEXT = 1000  # chars of the request sent to Laya
OPTION_EXAMPLES = 3  # E: examples per option (each option gets ~176/n_options tokens)
class LayaPlanner(Planner):
    def __init__(self, url: str | None = None, threshold: float | None = None, variant: str | None = None, none_label: bool = True):
        self.url, self.variant, self.none_label = url or config.LAYA_URL, variant or config.LAYA_VARIANT, none_label
        self.threshold = config.LAYA_THRESHOLD if threshold is None else threshold
        self._floors: dict = {}  # D: calibration key -> {type: confidence floor}
    async def _ask(self, text, questions):
        data = await post_json(self.url, {"state": f"User message: {text[:MAX_TEXT]}", "questions": questions})
        answers = data.get("answers")
        if not isinstance(answers, dict) or not answers:
            raise PlannerUnavailable("empty or missing answers")
        return answers
    async def plan(self, text, agent_types, examples=None):
        if not text.strip() or not agent_types:
            return []
        if self.variant == "A":
            return await self._noul(text, agent_types)
        use = (examples or {}) if self.variant != "B" else {}
        choice, conf = await self._choose(text, agent_types, use)
        if choice == NONE:
            return []
        floor = (await self._floor(agent_types, use)).get(choice, 0.0) if self.variant in ("D", "ED") else 0.0 if self.none_label else self.threshold
        return [choice] if conf >= floor else []
    async def _noul(self, text, agent_types):
        qs = {n: {"type": "noul", "instructions": f"Should this agent handle the user message? Agent: {d}"} for n, d in agent_types.items()}
        answers, scores = await self._ask(text, qs), {}
        for name in agent_types:
            try:
                scores[name] = float(answers[name]["noul"])
            except (KeyError, TypeError, ValueError) as e:
                raise PlannerUnavailable(f"unusable answer for {name}") from e
        best = max(scores, key=scores.get)
        last_decision.set({"variant": "A", "scores": scores, "threshold": self.threshold})
        return [best] if scores[best] >= self.threshold else []
    async def _choose(self, text, agent_types, examples):
        criteria = {n: d for n, d in agent_types.items() if n != NONE}
        ask = "Which agent should handle this user message?"
        if self.variant.startswith("E"):
            criteria = {n: "; ".join(examples.get(n, [])[:OPTION_EXAMPLES]) or d for n, d in criteria.items()}
        elif any(examples.get(n) for n in criteria):
            ask += " Sample requests per agent: " + " | ".join(f"{n}: " + "; ".join(examples[n]) for n in criteria if examples.get(n))
        if self.none_label:
            criteria[NONE] = NONE_SHORT if self.variant.startswith("E") else NONE_DESC
        if len(criteria) < 2:  # Laya needs 2+ options
            criteria.setdefault(NONE, NONE_DESC)
        q = {"route": {"type": "choice", "instructions": ask, "criteria": criteria}}
        try:
            a = (await self._ask(text, q))["route"]
            choice, conf = a["choice"], float(a["confidence"])
        except (KeyError, TypeError, ValueError) as e:
            raise PlannerUnavailable("unusable choice answer") from e
        if choice not in criteria:
            raise PlannerUnavailable(f"unknown label {choice!r}")
        last_decision.set({"variant": self.variant, "choice": choice, "confidence": conf, "probabilities": a.get("probabilities"), "options": list(criteria)})
        return choice, conf
    async def _floor(self, agent_types, examples) -> dict[str, float]:
        """Per type: 0.8 x the lower quartile of the confidence Laya gives that type's own examples with that example left out."""
        key = (tuple(agent_types.items()), tuple((k, tuple(v)) for k, v in sorted(examples.items())))
        if key not in self._floors:
            async def one(t, i):
                rest = {**examples, t: examples[t][:i] + examples[t][i + 1:]}
                c, conf = await self._choose(examples[t][i], agent_types, rest)
                return t, conf if c == t else 0.0
            got = await asyncio.gather(*(one(t, i) for t, ex in examples.items() if t in agent_types and len(ex) > 1 for i in range(len(ex))))
            self._floors[key] = {t: 0.8 * statistics.quantiles([c for u, c in got if u == t], n=4)[0] for t in {u for u, _ in got}}
        return self._floors[key]
