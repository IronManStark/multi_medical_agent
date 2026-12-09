from fastapi import APIRouter, Depends, HTTPException

from app.agents import list_agents
from app.llm.factory import list_available_models
from app.schemas.common import ApiResponse
from app.security.deps import require_permission
from app.services.llm_config_service import (
    LlmConfigPayload,
    LlmModelConfig,
    get_llm_config,
    save_llm_config,
    test_llm_connection,
)

router = APIRouter(prefix="/meta", tags=["meta"])


@router.get("/agents", response_model=ApiResponse)
async def get_agents() -> ApiResponse:
    return ApiResponse.ok(list_agents())


@router.get("/models", response_model=ApiResponse)
async def get_models() -> ApiResponse:
    return ApiResponse.ok(list_available_models())


@router.get("/llm-config", response_model=ApiResponse)
async def read_llm_config(
    _=Depends(require_permission("health")),
) -> ApiResponse:
    return ApiResponse.ok(get_llm_config())


@router.put("/llm-config", response_model=ApiResponse)
async def update_llm_config(
    payload: LlmConfigPayload, _=Depends(require_permission("health"))
) -> ApiResponse:
    try:
        data = save_llm_config(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ApiResponse.ok(data)


@router.post("/llm-config/test", response_model=ApiResponse)
async def test_llm_config(
    cfg: LlmModelConfig, _=Depends(require_permission("health"))
) -> ApiResponse:
    result = await test_llm_connection(cfg)
    return ApiResponse.ok(result)
