from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import StreamingResponse
from fastapi.security import HTTPBearer

from app.api.access import OPERATOR, VIEWER, audit
from app.core.errors import KnowledgeError, ProviderFailure, ProviderTimeout, ProviderUnavailable
from app.providers.base import ModelProvider
from app.schemas.api import ErrorResponse, Health, RunRequest, RunResponse, SystemStatus
from app.schemas.workflow import WorkflowRunRequest, WorkflowRunResponse
from app.schemas.supervised import SupervisedResponse
from app.services.supervised import SupervisedService
from app.schemas.research import ResearchResponse, StreamEvent, ToolCatalog
from app.services.research import ResearchWorkflow, require_tools, stream_research
from app.tools.network import registry
from app.schemas.runs import RunList, RunSummary
from app.schemas.studio import SavedRunRequest
from app.schemas.knowledge import DocumentKind, DocumentList, DocumentSummary
from app.services.execution import ExecutionService
from app.services.knowledge import UPLOAD_TYPES, KnowledgeBase
from app.services.runs import RunManager
from app.services.workflow import WorkflowService

# The request boundary enforces authentication. This dependency only adds the Authorize button to /docs.
router = APIRouter(dependencies=[Depends(HTTPBearer(auto_error=False, description="The ORCHIRAA_API_TOKEN value"))])


async def get_provider(request: Request) -> ModelProvider:
    return request.app.state.provider


Provider = Annotated[ModelProvider, Depends(get_provider)]


async def model_slot(request: Request):
    """Hold a model slot for the whole request, so model routes cannot pile onto the local model."""
    with request.app.state.model_slots.hold():
        yield


ModelSlot = Depends(model_slot)


async def get_runs(request: Request) -> RunManager:
    return request.app.state.runs


Runs = Annotated[RunManager, Depends(get_runs)]


def knowledge_of(request: Request) -> KnowledgeBase | None:
    # Apps used without their lifespan, as in some tests, have no document store.
    return getattr(request.app.state, "knowledge", None)


async def get_knowledge(request: Request) -> KnowledgeBase:
    knowledge = knowledge_of(request)
    if knowledge is None:
        raise KnowledgeError("knowledge_disabled")
    return knowledge


Knowledge = Annotated[KnowledgeBase, Depends(get_knowledge)]


def tools_of(request: Request):
    """The research tools, without those an administrator switched off."""
    tools = registry(request.app.state.settings, knowledge_of(request))
    runs = getattr(request.app.state, "runs", None)
    return tools if runs is None else tools.switched_off(runs.studio.disabled_tools())


async def get_service(provider: Provider) -> ExecutionService:
    return ExecutionService(provider)


async def get_workflow_service(request: Request, provider: Provider) -> WorkflowService:
    return WorkflowService(provider, request.app.state.settings)


async def get_supervised_service(request: Request, provider: Provider) -> SupervisedService:
    return SupervisedService(provider, request.app.state.settings)


@router.post("/api/v1/workflows/supervised/run", dependencies=[OPERATOR, ModelSlot], responses={
    code: {"model": ErrorResponse} for code in (400, 408, 409, 413, 415, 422, 500, 502, 503, 504)
})
async def run_supervised(body: WorkflowRunRequest, request: Request,
                         service: Annotated[SupervisedService, Depends(get_supervised_service)]) -> SupervisedResponse:
    """Route analysis and model-based reviews, then report on accepted findings."""
    return await service.run(body, request.state.request_id)


@router.get("/health")
async def health(request: Request) -> Health:
    return Health(version=request.app.version, registration=request.app.state.settings.self_registration)


@router.get("/api/v1/system/status", dependencies=[VIEWER])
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


@router.post("/api/v1/agents/run", dependencies=[OPERATOR, ModelSlot], responses={
    code: {"model": ErrorResponse} for code in (400, 408, 409, 413, 415, 422, 500, 502, 503, 504)
})
async def run_agent(body: RunRequest, request: Request,
                    service: Annotated[ExecutionService, Depends(get_service)]) -> RunResponse:
    return await service.run(body.objective, request.state.request_id)


@router.post("/api/v1/workflows/run", dependencies=[OPERATOR, ModelSlot], responses={
    code: {"model": ErrorResponse} for code in (400, 408, 409, 413, 415, 422, 500, 502, 503, 504)
})
async def run_workflow(body: WorkflowRunRequest, request: Request,
                       service: Annotated[WorkflowService, Depends(get_workflow_service)]) -> WorkflowRunResponse:
    """Run a bounded sequential plan. Findings are model-generated analysis."""
    return await service.run(body, request.state.request_id)

@router.get("/api/v1/tools", dependencies=[VIEWER])
async def available_tools(request: Request) -> ToolCatalog:
    return ToolCatalog(tools=tools_of(request).describe())


@router.post("/api/v1/workflows/research/run", dependencies=[OPERATOR, ModelSlot], responses={
    code: {"model": ErrorResponse} for code in (400, 408, 409, 413, 415, 422, 500, 502, 503, 504)
})
async def run_research(body: WorkflowRunRequest, request: Request, provider: Provider) -> ResearchResponse:
    settings = request.app.state.settings
    return await ResearchWorkflow(provider, settings, tools_of(request), request.state.request_id, body).run()


class EventStream(StreamingResponse):
    """Calls release once the response ends, even if the stream never started."""

    def __init__(self, events, release: Callable[[], None] | None):
        super().__init__(events, media_type="text/event-stream",
                         headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        self.release = release

    async def __call__(self, scope, receive, send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            if self.release:
                self.release()


def event_stream(events, release: Callable[[], None] | None = None) -> StreamingResponse:
    return EventStream(events, release)


@router.post("/api/v1/workflows/research/stream", dependencies=[OPERATOR], response_class=StreamingResponse, responses={
    200: {"model": StreamEvent, "content": {"text/event-stream": {}},
          "description": "Server-sent events. Each data line is one StreamEvent."},
    **{code: {"model": ErrorResponse} for code in (400, 408, 409, 413, 415, 422)}
})
async def stream_research_run(body: WorkflowRunRequest, request: Request, provider: Provider) -> StreamingResponse:
    """Run research and report progress as it happens. Failures after the start arrive as run_failed events."""
    settings = request.app.state.settings
    slots = request.app.state.model_slots
    tools = tools_of(request)
    require_tools(tools)
    slots.take()
    events = stream_research(provider, settings, tools, request.state.request_id, body)
    return event_stream(events, release=slots.give_back)


@router.post("/api/v1/runs", status_code=202, dependencies=[OPERATOR], responses={
    code: {"model": ErrorResponse} for code in (400, 404, 408, 409, 413, 415, 422, 429)
})
async def start_run(body: SavedRunRequest, request: Request, provider: Provider, runs: Runs) -> RunSummary:
    """Start a saved research run, optionally from a workflow template. It continues when the client disconnects."""
    run = runs.start(request.state.request_id, body, provider)
    audit(request, "run.started", "success", str(run.run_id),
          **({"template_id": str(run.template_id)} if run.template_id else {}))
    return run


@router.get("/api/v1/runs", dependencies=[VIEWER], responses={422: {"model": ErrorResponse}})
async def list_runs(runs: Runs, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> RunList:
    """List saved runs, newest first."""
    return RunList(runs=runs.store.recent(limit))


@router.get("/api/v1/runs/{run_id}", dependencies=[VIEWER], responses={code: {"model": ErrorResponse} for code in (404, 422)})
async def get_run(run_id: UUID, runs: Runs) -> RunSummary:
    return runs.get(run_id)


@router.get("/api/v1/runs/{run_id}/events", dependencies=[VIEWER], response_class=StreamingResponse, responses={
    200: {"model": StreamEvent, "content": {"text/event-stream": {}},
          "description": "Server-sent events. Each data line is one StreamEvent."},
    **{code: {"model": ErrorResponse} for code in (404, 422)}
})
async def follow_run(run_id: UUID, runs: Runs,
                     after: Annotated[int, Query(ge=0, le=1_000_000)] = 0) -> StreamingResponse:
    """Replay saved events after a sequence number, then follow the run. Leaving does not stop it."""
    runs.get(run_id)
    return event_stream(runs.follow(run_id, after))


@router.post("/api/v1/runs/{run_id}/cancel", dependencies=[OPERATOR], responses={
    code: {"model": ErrorResponse} for code in (404, 415, 422)
})
async def cancel_run(run_id: UUID, request: Request, runs: Runs) -> RunSummary:
    """Stop an active run. A finished run is returned unchanged."""
    run = await runs.cancel(run_id)
    audit(request, "run.cancelled", "success", str(run_id))
    return run


@router.post("/api/v1/documents", status_code=201, dependencies=[OPERATOR, ModelSlot], openapi_extra={
    "requestBody": {"required": True, "content": {t: {"schema": {"type": "string", "format": "binary"}}
                                                  for t in UPLOAD_TYPES}}
}, responses={code: {"model": ErrorResponse} for code in (400, 408, 409, 413, 415, 422, 502, 503, 504)})
async def upload_document(request: Request, knowledge: Knowledge,
                          title: Annotated[str, Query(min_length=1, max_length=200, pattern=r"\S")]) -> DocumentSummary:
    """Upload UTF-8 text, Markdown or a text PDF as the raw body. It is chunked and embedded for document_search."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    document = await knowledge.upload(title.strip(), media_type, await request.body())
    audit(request, "document.uploaded", "success", str(document.document_id), media_type=media_type,
          chunk_count=document.chunk_count)
    return document


@router.get("/api/v1/documents", dependencies=[VIEWER], responses={422: {"model": ErrorResponse}})
async def list_documents(request: Request, limit: Annotated[int, Query(ge=1, le=500)] = 100,
                         kind: DocumentKind | None = None) -> DocumentList:
    """List uploaded documents and run memories, newest first. Works while documents are off."""
    knowledge = knowledge_of(request)
    if knowledge is None:
        return DocumentList(enabled=False, embed_model=None, documents=[])
    return knowledge.catalog(limit, kind)


@router.delete("/api/v1/documents/{document_id}", status_code=204, dependencies=[OPERATOR],
               responses={code: {"model": ErrorResponse} for code in (404, 422, 503)})
async def delete_document(document_id: UUID, request: Request, knowledge: Knowledge) -> Response:
    knowledge.delete(document_id)
    audit(request, "document.deleted", "success", str(document_id))
    return Response(status_code=204)
