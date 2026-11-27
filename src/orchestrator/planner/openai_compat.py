"""Any OpenAI-compatible /chat/completions endpoint (default: local Ollama, qwen2.5) picks one type name or none."""
from src import config
from .base import Planner, PlannerUnavailable, post_json
class OpenAICompatPlanner(Planner):
    async def plan(self, text, agent_types, examples=None):
        menu = "\n".join(f"- {n}: {d}" for n, d in agent_types.items())
        prompt = (f"Agent types:\n{menu}\n\nRequest: {text}\n\n"
                  "Answer with only the one agent type name that should handle the request, or none if no type fits.")
        data = await post_json(config.OPENAI_BASE_URL.rstrip("/") + "/chat/completions",
                               {"model": config.OPENAI_MODEL, "temperature": 0,
                                "messages": [{"role": "user", "content": prompt}]},
                               {"Authorization": f"Bearer {config.OPENAI_API_KEY}"})
        try:
            answer = data["choices"][0]["message"]["content"].strip().lower()
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise PlannerUnavailable("unusable reply") from e
        if not answer:
            raise PlannerUnavailable("empty answer")
        return [n for n in agent_types if n in answer][:1]
