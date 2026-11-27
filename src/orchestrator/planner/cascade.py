"""Laya first, OpenAI when Laya is not sure. PLANNER=cascade.
Laya answers in ~60 ms for free. Its pick of an agent stands when its confidence is at least CASCADE_FLOOR. Its "none" never
stands on its own: Laya is often confidently wrong in that direction (a sure "none" for requests an agent handles), so every
rejection, and every pick under the floor, goes to the OpenAI-compatible backup and that answer wins.
If one of the two is unreachable the other one decides; only when both are down is the planner unavailable (request parks)."""
from src import config
from .base import Planner, PlannerUnavailable, last_decision
from .laya import LayaPlanner
from .openai_compat import OpenAICompatPlanner


def laya_confidence(d: dict | None) -> float:
    """Confidence of Laya's own pick: `confidence` for the choice variants, the best `noul` score for variant A."""
    if not d:
        return 0.0
    if d.get("confidence") is not None:
        return float(d["confidence"])
    return max((d.get("scores") or {0: 0.0}).values())


class CascadePlanner(Planner):
    def __init__(self, primary: Planner | None = None, backup: Planner | None = None, floor: float | None = None):
        self.primary, self.backup = primary or LayaPlanner(), backup or OpenAICompatPlanner()
        self.floor = config.CASCADE_FLOOR if floor is None else floor

    async def plan(self, text, agent_types, examples=None):
        decision = {"planner": "cascade", "floor": self.floor}
        try:
            last_decision.set(None)
            first = await self.primary.plan(text, agent_types, examples)
            laya = last_decision.get() or {}
            conf = laya_confidence(laya)
            decision["laya"] = {"choice": first[0] if first else "none", "confidence": conf, "probabilities": laya.get("probabilities")}
            if first and conf >= self.floor:
                last_decision.set({**decision, "decided_by": "laya", "choice": decision["laya"]["choice"], "confidence": conf})
                return first
            reason = "laya said none" if not first else f"laya {conf:.0%} < {self.floor:.0%}"
        except PlannerUnavailable as e:
            first, reason = None, f"laya unavailable: {e}"
            decision["laya"] = {"error": str(e)}
        try:
            last_decision.set(None)
            chosen = await self.backup.plan(text, agent_types, examples)
            backup = last_decision.get() or {}
        except PlannerUnavailable as e:
            if first is None:
                raise PlannerUnavailable(f"both planners down ({reason}; backup: {e})") from e
            last_decision.set({**decision, "decided_by": "laya", "escalated": reason, "backup": {"error": str(e)},
                               "choice": decision["laya"]["choice"]})
            return first  # backup down: Laya's unsure answer beats parking the request
        last_decision.set({**decision, "decided_by": "openai", "escalated": reason,
                           "backup": {"model": backup.get("model"), "choice": chosen[0] if chosen else "none"},
                           "choice": chosen[0] if chosen else "none"})
        return chosen
