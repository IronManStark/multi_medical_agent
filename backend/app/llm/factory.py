import json
import re

from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from app.core.config import ModelEndpoint, settings

_PLACEHOLDER_KEY = "EMPTY"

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
