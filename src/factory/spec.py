"""AgentSpec and the skill planner. `plan_skills` is the one seam where an LLM can replace keyword matching."""
from dataclasses import asdict, dataclass, field
from src.agents import all_agent_types
@dataclass
class AgentSpec:
    name: str
    goal_prompt: str
    skills: list[str] = field(default_factory=list)  # skill NAMEs from the registry
    def to_dict(self) -> dict:
        return asdict(self)
    @classmethod
    def from_dict(cls, d: dict) -> "AgentSpec":
        return cls(d["name"], d["goal_prompt"], list(d["skills"]))
def plan_skills(goal_prompt: str) -> list[str]:
    """Names of skills whose keywords appear in the prompt. Empty list means 'cannot build this agent'."""
    low = goal_prompt.lower()
    return [s.NAME for s in all_agent_types() if any(k.lower() in low for k in s.KEYWORDS)]
