"""Any OpenAI-compatible /chat/completions endpoint (default: local Ollama, qwen2.5) picks one type name or none.
Gets the same input as Laya variant C: each type's description and its example requests (from the Agent Cards)."""
import re
from src import config
from .base import Planner, PlannerUnavailable, last_decision, post_json
THINK = re.compile(r"<think>.*?(</think>|$)", re.S)  # reasoning models (qwen3) may think out loud first
REASONING = ("gpt-5", "gpt-6", "o1", "o3", "o4")  # default temperature only, take reasoning_effort


def lowest_effort(model: str) -> str:
    """Least reasoning the model accepts: gpt-5.1+ and gpt-6* take "none", gpt-5 and the o-series stop at "minimal"/"low"."""
    if re.match(r"gpt-5\.\d|gpt-6", model):
        return "none"
    return "minimal" if model.startswith("gpt-5") else "low"


ASK = {
    "strict": "Answer with only the one agent type name that should handle the request, or none if no type fits.",
    "best_guess": ("Infer what the user most likely wants, even when the request is short or indirect, and pick the agent type "
                   "whose ability is closest to it, even if that agent can only help with part of it. Answer none only when "
                   "no agent is related at all (greetings, chit-chat, general knowledge, or a task in a different area). "
                   "Answer with only the one agent type name, or none."),
}


class OpenAICompatPlanner(Planner):
    def __init__(self, model: str | None = None, prompt: str | None = None):
        self.model, self.prompt = model or config.OPENAI_MODEL, prompt or config.OPENAI_PROMPT
        if self.prompt not in ASK:
            raise ValueError(f"unknown OPENAI_PROMPT {self.prompt!r} ({'|'.join(ASK)})")
    def _body(self, prompt: str) -> dict:
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}]}
        if "api.openai.com" in config.OPENAI_BASE_URL:
            # OpenAI's current models take max_completion_tokens (max_tokens is rejected); reasoning models (gpt-5*, o*)
            # only accept the default temperature and spend tokens on hidden reasoning, so the budget stays generous.
            body["max_completion_tokens"] = 4096
            if not self.model.startswith(REASONING):
                body["temperature"] = 0
            else:
                body["reasoning_effort"] = config.OPENAI_REASONING_EFFORT or lowest_effort(self.model)
        else:
            body.update(temperature=0, max_tokens=4096)
        return body

    async def plan(self, text, agent_types, examples=None):
        if not text.strip() or not agent_types:
            return []
        def line(n, d):
            ex = (examples or {}).get(n)
            return f"- {n}: {d}" + (f" Examples: " + "; ".join(ex) if ex else "")
        menu = "\n".join(line(n, d) for n, d in agent_types.items())
        prompt = f"Agent types:\n{menu}\n\nRequest: {text}\n\n{ASK[self.prompt]}"
        data = await post_json(config.OPENAI_BASE_URL.rstrip("/") + "/chat/completions",
                               self._body(prompt),
                               {"Authorization": f"Bearer {config.OPENAI_API_KEY}"})
        try:
            raw = data["choices"][0]["message"]["content"]
            answer = THINK.sub("", raw).strip().lower()
        except (KeyError, IndexError, TypeError, AttributeError) as e:
            raise PlannerUnavailable("unusable reply") from e
        if not answer:
            raise PlannerUnavailable("empty answer")
        word = re.sub(r"[^a-z0-9_]", "", answer.split()[0]) if answer.split() else ""
        if word == "none":  # an explanation after "none" may mention agent names: it is still no route
            chosen = []
        else:
            chosen = [word] if word in agent_types else [n for n in agent_types if n in answer][:1]  # exact first, then mentioned
        last_decision.set({"planner": "openai", "model": self.model, "prompt": self.prompt, "choice": chosen[0] if chosen else "none", "answer": answer[:80]})
        return chosen
