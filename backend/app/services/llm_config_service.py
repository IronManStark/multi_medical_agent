"""LLM 模型配置的运行时管理服务。

支持在前端"基础设施状态"页直接编辑大模型配置（含院内私有化部署的
OpenAI 兼容端点，如 vLLM/Ollama/Qwen 等），无需手工改 .env、无需重启：

- 读取：api_key 掩码返回（不回传明文）；
- 保存：未填写 api_key 的行保留原密钥；写回 backend/.env（只更新对应行，
  其他配置原样保留），并热更新内存中的 settings 单例（factory 无实例缓存，立即生效）；
- 测试：用填写的配置发一次极简对话，验证端点/模型/密钥可用性。
"""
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
    """sk-abc...xyz → sk-***wxyz；短密钥全掩码。"""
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
    """替换或追加 KEY=... 行（value 为单行，不做引号包裹）。"""
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    new_line = f"{key}={value}"
    for i, line in enumerate(lines):
        if pattern.match(line):
            lines[i] = new_line
            return lines
    lines.append(new_line)
    return lines


def save_llm_config(payload: LlmConfigPayload) -> dict:
    # 业务校验：名称唯一、默认模型必须存在
    names = [m.name for m in payload.models]
    if len(set(names)) != len(names):
        raise ValueError("模型显示名(name)不能重复")
    if payload.default_model not in names:
        raise ValueError(f"默认模型必须是已配置模型之一：{names}")
    for m in payload.models:
        if not m.base_url.startswith(("http://", "https://")):
            raise ValueError(f"[{m.name}] base_url 必须以 http:// 或 https:// 开头")

    # 未填 api_key 时保留原密钥（前端编辑场景密钥框留空=不改）
    old_map = {ep.name: ep.api_key for ep in settings.model_endpoints()}
    merged: list[LlmModelConfig] = []
    for m in payload.models:
        if not m.api_key and m.name in old_map:
            m.api_key = old_map[m.name]
        merged.append(m)

    models_json = json.dumps(
        [m.model_dump() for m in merged], ensure_ascii=False, separators=(",", ":")
    )

    # 写回 .env（保留其他行/注释/空行）
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8").splitlines()
    else:
        lines = []
    lines = _upsert_env_line(lines, "LLM_MODELS", models_json)
    lines = _upsert_env_line(lines, "LLM_DEFAULT_MODEL", payload.default_model)
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 热更新内存单例（factory 每次 build 新实例，无需额外清缓存）
    settings.llm_models = models_json
    settings.llm_default_model = payload.default_model
    logger.info("LLM 配置已更新并热生效：%s（默认 %s）", names, payload.default_model)

    return get_llm_config()


async def test_llm_connection(cfg: LlmModelConfig) -> dict:
    """用给定配置发一次极简对话，验证端点/模型/密钥。"""
    from langchain_core.messages import HumanMessage
    from langchain_openai import ChatOpenAI

    # 未填 key 时用同名旧 key（便于"只改 URL 后直接测试"）；
    # 内网无鉴权端点（vLLM/Ollama 等）允许密钥为空，用占位值 EMPTY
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
