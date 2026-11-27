"""AgentSpec. Which skills an agent gets comes from the planner (src/orchestrator/planner.py)."""
from dataclasses import asdict, dataclass, field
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
