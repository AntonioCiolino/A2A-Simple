"""Agent Card built from an AgentSpec-like object (name, goal_prompt) and its skills."""
from a2a.types import AgentCapabilities, AgentCard, AgentInterface, AgentSkill


def make_card(spec, skills, url: str) -> AgentCard:
    return AgentCard(
        name=spec.name,
        description=spec.goal_prompt,
        version="1.0.0",
        supported_interfaces=[AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version="1.0")],
        capabilities=AgentCapabilities(streaming=False),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[AgentSkill(id=s.NAME, name=s.NAME, description=s.DESCRIPTION, tags=[s.NAME],
                            examples=list(getattr(s, "EXAMPLES", [])))
                for s in skills],
    )
