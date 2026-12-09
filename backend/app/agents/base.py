from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass
class AgentDescriptor:
    agent_id: str
    name: str
    description: str
    enabled: bool = True
    icon: str | None = None


class BaseAgent(ABC):
    descriptor: AgentDescriptor

    @property
    def agent_id(self) -> str:
        return self.descriptor.agent_id

    @property
    def enabled(self) -> bool:
        return self.descriptor.enabled

    @abstractmethod
    def build_graph(self):
        ...
