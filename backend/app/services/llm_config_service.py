import json
import logging
import re

from pydantic import BaseModel, Field

from app.core.config import BACKEND_DIR, settings

logger = logging.getLogger(__name__)

ENV_PATH = BACKEND_DIR / ".env"


class LlmModelConfig(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    model: str = Field(min_length=1, max_length=128)
    base_url: str = Field(min_length=1, max_length=256)
    api_key: str = Field(default="", max_length=256)
    temperature: float = Field(default=0.2, ge=0, le=2)


class LlmConfigPayload(BaseModel):
    default_model: str = Field(min_length=1, max_length=64)
    models: list[LlmModelConfig] = Field(min_length=1, max_length=20)


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "******"
    return f"{key[:3]}***{key[-4:]}"


def get_llm_config() -> dict:
    endpoints = settings.model_endpoints()
    return {
        "default_model": settings.llm_default_model,
        "models": [
            {
                "name": ep.name,
                "model": ep.model,
                "base_url": ep.base_url,
                "api_key_masked": mask_key(ep.api_key),
                "has_key": bool(ep.api_key),
                "temperature": ep.temperature,
            }
            for ep in endpoints
        ],
    }


def _upsert_env_line(lines: list[str], key: str, value: str) -> list[str]:
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    new_line = f"{key}={value}"
    for i, line in enumerate(lines):
        if pattern.match(line):
            lines[i] = new_line
            return lines
    lines.append(new_line)
    return lines


def save_llm_config(payload: LlmConfigPayload) -> dict:
    names = [m.name for m in payload.models]
    if len(set(names)) != len(names):
        raise ValueError("模型显示名(name)不能重复")
    if payload.default_model not in names:
        raise ValueError(f"默认模型必须是已配置模型之一：{names}")
    for m in payload.models:
        if not m.base_url.startswith(("http://", "https://")):
            raise ValueError(f"[{m.name}] base_url 必须以 http:// 或 https:// 开头")

    old_map = {ep.name: ep.api_key for ep in settings.model_endpoints()}
    merged: list[LlmModelConfig] = []
    for m in payload.models:
        if not m.api_key and m.name in old_map:
            m.api_key = old_map[m.name]
        merged.append(m)

    models_json = json.dumps(
        [m.model_dump() for m in merged], ensure_ascii=False, separators=(",", ":")
    )

    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    else:
        lines = []
    lines = _upsert_env_line(lines, "LLM_MODELS", models_json)
    lines = _upsert_env_line(lines, "LLM_DEFAULT_MODEL", payload.default_model)
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    settings.llm_models = models_json
    settings.llm_default_model = payload.default_model
    logger.info("LLM 配置已更新并热生效：%s（默认 %s）", names, payload.default_model)

    return get_llm_config()


async def test_llm_connection(cfg: LlmModelConfig) -> dict:
    from langchain_core.messages import HumanMessage
    from langchain_openai import ChatOpenAI

    old_key = {ep.name: ep.api_key for ep in settings.model_endpoints()}.get(cfg.name, "")
    api_key = cfg.api_key or old_key or "EMPTY"

    llm = ChatOpenAI(
        model=cfg.model,
        openai_api_base=cfg.base_url,
        openai_api_key=api_key,
        temperature=0,
        timeout=20,
        max_tokens=8,
    )
    try:
        resp = await llm.ainvoke([HumanMessage(content="ping")])
        reply = (resp.content or "").strip()
        return {"ok": True, "reply": reply[:50]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:300]}"}
