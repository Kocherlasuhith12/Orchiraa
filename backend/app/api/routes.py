from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.errors import ProviderFailure, ProviderTimeout, ProviderUnavailable
from app.providers.base import ModelProvider
from app.schemas.api import ErrorResponse, Health, RunRequest, RunResponse, SystemStatus
from app.services.execution import ExecutionService

router = APIRouter()


async def get_provider(request: Request) -> ModelProvider:
    return request.app.state.provider


Provider = Annotated[ModelProvider, Depends(get_provider)]


async def get_service(provider: Provider) -> ExecutionService:
    return ExecutionService(provider)


@router.get("/health")
async def health(request: Request) -> Health:
    return Health(version=request.app.version)


@router.get("/api/v1/system/status")
async def system_status(request: Request, provider: Provider) -> SystemStatus:
    settings = request.app.state.settings
    status = SystemStatus(provider=settings.provider, model=settings.model,
                          provider_status="available", model_status="unknown")
    try:
        status.model_status = "installed" if await provider.has_model() else "missing"
    except ProviderUnavailable:
        status.provider_status = "unavailable"
    except ProviderTimeout:
        status.provider_status = "timeout"
    except ProviderFailure:
        status.provider_status = "error"
    return status


@router.post("/api/v1/agents/run", responses={
    code: {"model": ErrorResponse} for code in (400, 408, 413, 415, 422, 500, 502, 503, 504)
})
async def run_agent(body: RunRequest, request: Request,
                    service: Annotated[ExecutionService, Depends(get_service)]) -> RunResponse:
    return await service.run(body.objective, request.state.request_id)
