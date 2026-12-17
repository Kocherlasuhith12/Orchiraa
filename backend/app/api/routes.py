from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.core.errors import ProviderFailure, ProviderTimeout, ProviderUnavailable
from app.providers.base import ModelProvider
from app.schemas.api import ErrorResponse, Health, RunRequest, RunResponse, SystemStatus
from app.schemas.workflow import WorkflowRunRequest, WorkflowRunResponse
from app.schemas.supervised import SupervisedResponse
from app.services.supervised import SupervisedService
from app.schemas.research import ResearchResponse, StreamEvent, ToolCatalog
from app.services.research import ResearchWorkflow, stream_research
from app.tools.network import registry
from app.services.execution import ExecutionService
from app.services.workflow import WorkflowService

router = APIRouter()


async def get_provider(request: Request) -> ModelProvider:
    return request.app.state.provider


Provider = Annotated[ModelProvider, Depends(get_provider)]


async def get_service(provider: Provider) -> ExecutionService:
    return ExecutionService(provider)


async def get_workflow_service(request: Request, provider: Provider) -> WorkflowService:
    return WorkflowService(provider, request.app.state.settings)


async def get_supervised_service(request: Request, provider: Provider) -> SupervisedService:
    return SupervisedService(provider, request.app.state.settings)


@router.post("/api/v1/workflows/supervised/run", responses={
    code: {"model": ErrorResponse} for code in (400, 408, 413, 415, 422, 500, 502, 503, 504)
})
async def run_supervised(body: WorkflowRunRequest, request: Request,
                         service: Annotated[SupervisedService, Depends(get_supervised_service)]) -> SupervisedResponse:
    """Route analysis and model-based reviews, then report on accepted findings."""
    return await service.run(body, request.state.request_id)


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


@router.post("/api/v1/workflows/run", responses={
    code: {"model": ErrorResponse} for code in (400, 408, 413, 415, 422, 500, 502, 503, 504)
})
async def run_workflow(body: WorkflowRunRequest, request: Request,
                       service: Annotated[WorkflowService, Depends(get_workflow_service)]) -> WorkflowRunResponse:
    """Run a bounded sequential plan. Findings are model-generated analysis."""
    return await service.run(body, request.state.request_id)

@router.get("/api/v1/tools")
async def available_tools(request: Request) -> ToolCatalog:
    return ToolCatalog(tools=registry(request.app.state.settings).describe())


@router.post("/api/v1/workflows/research/run", responses={
    code: {"model": ErrorResponse} for code in (400, 408, 413, 415, 422, 500, 502, 503, 504)
})
async def run_research(body: WorkflowRunRequest, request: Request, provider: Provider) -> ResearchResponse:
    settings = request.app.state.settings
    return await ResearchWorkflow(provider, settings, registry(settings), request.state.request_id, body).run()


@router.post("/api/v1/workflows/research/stream", response_class=StreamingResponse, responses={
    200: {"model": StreamEvent, "content": {"text/event-stream": {}},
          "description": "Server-sent events. Each data line is one StreamEvent."},
    **{code: {"model": ErrorResponse} for code in (400, 408, 413, 415, 422)}
})
async def stream_research_run(body: WorkflowRunRequest, request: Request, provider: Provider) -> StreamingResponse:
    """Run research and report progress as it happens. Failures after the start arrive as run_failed events."""
    settings = request.app.state.settings
    events = stream_research(provider, settings, registry(settings), request.state.request_id, body)
    return StreamingResponse(events, media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
