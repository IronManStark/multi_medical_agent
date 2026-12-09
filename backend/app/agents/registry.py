from app.agents.base import AgentDescriptor, BaseAgent


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, BaseAgent] = {}
        self._reserved: dict[str, AgentDescriptor] = {}

    def register(self, agent: BaseAgent) -> None:
        self._agents[agent.agent_id] = agent

    def reserve(self, agent_id: str, name: str, description: str) -> None:
        self._reserved[agent_id] = AgentDescriptor(
            agent_id=agent_id,
            name=name,
            description=description,
            enabled=False,
        )

    def get(self, agent_id: str) -> BaseAgent | None:
        return self._agents.get(agent_id)

    def default_agent(self) -> BaseAgent:
        return next(iter(self._agents.values()))

    def list_descriptors(self) -> list[AgentDescriptor]:
        enabled = [a.descriptor for a in self._agents.values()]
        return enabled + list(self._reserved.values())


AGENT_REGISTRY = AgentRegistry()


def get_agent(agent_id: str) -> BaseAgent | None:
    return AGENT_REGISTRY.get(agent_id)


def list_agents() -> list[dict]:
    return [
        {
            "agent_id": d.agent_id,
            "name": d.name,
            "description": d.description,
            "enabled": d.enabled,
        }
        for d in AGENT_REGISTRY.list_descriptors()
    ]
