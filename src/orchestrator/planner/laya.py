"""Laya /v1/systemone: one POST, `state` = user text, one `noul` question per agent type (format of laya/gate.py)."""
from src import config
from .base import Planner, PlannerUnavailable, post_json
class LayaPlanner(Planner):
    def __init__(self, url: str | None = None, threshold: float | None = None):
        self.url = url or config.LAYA_URL
        self.threshold = config.LAYA_THRESHOLD if threshold is None else threshold
    async def plan(self, text, agent_types):
        questions = {name: {"type": "noul", "instructions": f"Should this agent handle the user message? Agent: {desc}"}
                     for name, desc in agent_types.items()}
        answers = (await post_json(self.url, {"state": f"User message: {text}", "questions": questions})).get("answers")
        if not isinstance(answers, dict) or not answers:
            raise PlannerUnavailable("empty or missing answers")
        scores = {}
        for name in agent_types:
            try:
                scores[name] = float(answers[name]["noul"])
            except (KeyError, TypeError, ValueError) as e:
                raise PlannerUnavailable(f"unusable answer for {name}") from e
        best = max(scores, key=scores.get)
        return [best] if scores[best] >= self.threshold else []
