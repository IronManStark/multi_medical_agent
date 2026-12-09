"""模型工厂：按名称构建 LLM / Embedding 实例。

- 所有模型均通过 OpenAI 兼容协议接入（云端或本地模型端点均可）；
- .env 的 LLM_MODELS(JSON 数组) 可配置多个模型，编排层按名称取用；
- 无鉴权的内网/私有化端点（vLLM/Ollama 等）允许 api_key 为空，
  构建时使用占位密钥 "EMPTY"；端点本身未配置(model/base_url 缺失)才返回 None。
"""
import json
import re

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.core.config import ModelEndpoint, settings

# OpenAI SDK 必须传一个非空 api_key；无鉴权本地服务用占位值
_PLACEHOLDER_KEY = "EMPTY"

# 最终答复 LLM 调用的 tag：流式输出时据此区分「给用户看的最终答复」
# 与「中间结构化抽取（意图/指标/评估 JSON）」，只推送前者。
FINAL_ANSWER_TAG = "final_answer"


def _endpoint_usable(ep: ModelEndpoint | None) -> bool:
    return bool(ep and ep.model and ep.base_url)


def list_available_models() -> list[dict]:
    return [
        {
            "name": ep.name,
            "model": ep.model,
            "base_url": ep.base_url,
            "configured": _endpoint_usable(ep),
            "has_key": bool(ep.api_key),
            "is_default": ep.name == settings.llm_default_model,
        }
        for ep in settings.model_endpoints()
    ]


def is_llm_ready(name: str | None = None) -> bool:
    return _endpoint_usable(settings.get_endpoint(name))


def build_chat_model(
    name: str | None = None,
    *,
    temperature: float | None = None,
    **kwargs,
) -> ChatOpenAI | None:
    """按配置名构建对话模型；端点未配置(model/base_url 缺失)返回 None。

    kwargs 透传给 ChatOpenAI（如 request_timeout、max_tokens）。
    """
    ep: ModelEndpoint | None = settings.get_endpoint(name)
    if not _endpoint_usable(ep):
        return None
    return ChatOpenAI(
        model=ep.model,
        openai_api_base=ep.base_url,
        openai_api_key=ep.api_key or _PLACEHOLDER_KEY,
        temperature=ep.temperature if temperature is None else temperature,
        **kwargs,
    )


def build_embeddings() -> OpenAIEmbeddings | None:
    if not settings.embedding_api_key:
        return None
    return OpenAIEmbeddings(
        model=settings.embedding_model,
        openai_api_base=settings.embedding_base_url,
        openai_api_key=settings.embedding_api_key,
    )


def extract_json(text: str) -> dict | list | None:
    """从 LLM 输出中容错提取 JSON。

    兼容 reasoning 模型（reasoning 在独立字段、content 为正文）与
    不支持 `response_format=json_object` 的本地端点（vLLM/Ollama/LM Studio 等），
    后者只接受 json_schema/text，故统一以 text 模式让模型输出 JSON 后在此解析：
    1. 去掉 ```json ... ``` markdown 围栏；
    2. 直接 json.loads；
    3. 截取首个 { 或 [ 到末个 } 或 ] 再解析。
    """
    if not text:
        return None
    t = text.strip()
    m = re.search(r"```(?:json)?\s*([\s\S]*?)```", t)
    if m:
        t = m.group(1).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_ch, close_ch in (("{", "}"), ("[", "]")):
        start = t.find(open_ch)
        end = t.rfind(close_ch)
        if start != -1 and end > start:
            try:
                return json.loads(t[start : end + 1])
            except json.JSONDecodeError:
                continue
    return None
