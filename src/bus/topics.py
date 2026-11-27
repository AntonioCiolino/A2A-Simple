"""Topic names and payload contracts."""
REQUEST_NEW = "request.new"        # {message_id, text}
FACTORY_CREATE = "factory.create"  # {goal_prompt, request_id, skills?}
FACTORY_DELETE = "factory.delete"  # {agent_id, request_id}: stop a managed agent and remove it
AGENT_UP = "agent.up"              # {agent_id, name, url, skills}
AGENT_DOWN = "agent.down"          # {agent_id, reason}
WORK = "work."                     # work.<agent_id>   {message_id, task_id, text}
RESULT = "result."                 # result.<task_id>  {message_id, status: 'done'|'failed'|'dead', text}
EVENT = "event."                   # event.*  free form


def work(agent_id: str) -> str:
    return WORK + agent_id


def result(task_id: str) -> str:
    return RESULT + task_id
