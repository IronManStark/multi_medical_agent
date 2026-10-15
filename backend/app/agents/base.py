"""Agent 抽象协议：平台上每个专业 Agent 都实现该接口。"""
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
    """所有专业 Agent 的基类。

    每个 Agent 自带一个编译后的 LangGraph 子图，
    由平台级 Orchestrator 统一路由调度。
    """

    descriptor: AgentDescriptor

    @property
    def agent_id(self) -> str:
        return self.descriptor.agent_id

    @property
    def enabled(self) -> bool:
        return self.descriptor.enabled

    @abstractmethod
    def build_graph(self):
        """返回编译后的 LangGraph 可执行图。"""
        raise NotImplementedError
