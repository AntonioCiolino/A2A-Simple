"""Agent Card built from an AgentSpec-like object (name, goal_prompt) and its skills."""
from a2a.types import AgentCapabilities, AgentCard, AgentExtension, AgentInterface, AgentSkill

# A2A has no standard field for "may this failed task be retried". This extension declares how our agents say it:
# a TASK_STATE_FAILED status message carries metadata {RETRY_EXTENSION: {"retryable": bool}}. Clients that do not
# know the extension still get a normal failed task with a human-readable reason.
CALLER = "caller"  # message metadata key naming who sent an A2A message (orchestrator or an agent), for tracing
RETRY_EXTENSION = "https://github.com/AntonioCiolino/A2A-Simple/ext/retry/v1"
RETRY_DESCRIPTION = ("Failed tasks state whether a retry can succeed: the status message metadata holds "
                     f"{{'{RETRY_EXTENSION}': {{'retryable': true|false}}}}. Retryable failures are temporary "
                     "(try again later); non-retryable ones will fail the same way again. Requests outside the "
                     "agent's feature set are TASK_STATE_REJECTED, not failed; missing details are TASK_STATE_INPUT_REQUIRED.")


def make_card(spec, skills, url: str) -> AgentCard:
    return AgentCard(
        name=spec.name,
        description=spec.goal_prompt,
        version="1.0.0",
        supported_interfaces=[AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version="1.0")],
        capabilities=AgentCapabilities(streaming=False, extensions=[
            AgentExtension(uri=RETRY_EXTENSION, description=RETRY_DESCRIPTION, required=False)]),
        default_input_modes=["text/plain"],
        default_output_modes=["text/plain"],
        skills=[AgentSkill(id=s.NAME, name=s.NAME, description=s.DESCRIPTION, tags=[s.NAME, *getattr(s, "TAGS", [])],  # TAGS: capabilities other agents discover by (GET /registry?tag=)
                           
                            examples=list(getattr(s, "EXAMPLES", [])))
                for s in skills],
    )


def card_json(agent_type, url: str = "") -> dict:
    """The Agent Card of one agent type as JSON (the same shape /.well-known/agent-card.json serves), built from its code."""
    from types import SimpleNamespace
    from google.protobuf.json_format import MessageToDict
    return MessageToDict(make_card(SimpleNamespace(name=agent_type.NAME, goal_prompt=agent_type.DESCRIPTION), [agent_type], url))
