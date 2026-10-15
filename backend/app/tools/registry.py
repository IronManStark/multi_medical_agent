"""function calling 工具注册中心。

自定义函数用 @tool_function 注册，附带名称、描述、参数 JSON Schema，
后续通过 bind_tools 交给 LLM 决策调用；也可被编排图节点直接调用。
"""
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

ToolHandler = Callable[..., Awaitable[Any]]


@dataclass
class RegisteredTool:
    name: str
    description: str
    parameters: dict
    handler: ToolHandler
    tags: list[str] = field(default_factory=list)


_TOOL_POOL: dict[str, RegisteredTool] = {}


def tool_function(name: str, description: str, parameters: dict, tags: list[str] | None = None):
    def deco(fn: ToolHandler) -> ToolHandler:
        _TOOL_POOL[name] = RegisteredTool(
            name=name,
            description=description,
            parameters=parameters,
            handler=fn,
            tags=tags or [],
        )
        return fn

    return deco


def get_tool(name: str) -> RegisteredTool | None:
    return _TOOL_POOL.get(name)


def all_tools() -> list[RegisteredTool]:
    return list(_TOOL_POOL.values())


def langchain_tool_specs() -> list[dict]:
    """转成 OpenAI function calling 的 tools 描述结构。"""
    return [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description,
                "parameters": t.parameters,
            },
        }
        for t in all_tools()
    ]


async def invoke_tool(name: str, **kwargs: Any) -> Any:
    tool = get_tool(name)
    if tool is None:
        raise KeyError(f"未注册的函数: {name}")
    return await tool.handler(**kwargs)
