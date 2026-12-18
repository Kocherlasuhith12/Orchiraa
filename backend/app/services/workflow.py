import asyncio
from time import perf_counter_ns
from uuid import UUID

from langgraph.errors import GraphRecursionError
from langsmith import tracing_context

from app.core.config import Settings
from app.core.errors import AppError, BudgetExceeded, InvalidState, WorkflowTimeout
from app.orchestration.graph import WorkflowGraph
from app.orchestration.state import WorkflowState
from app.providers.base import ModelProvider
from app.schemas.workflow import WorkflowRunRequest, WorkflowRunResponse
from app.services.usage import TokenMeter, metered


class WorkflowService:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings

    async def run(self, request: WorkflowRunRequest, execution_id: UUID) -> WorkflowRunResponse:
        started = perf_counter_ns()
        settings = self.settings
        requested = request.max_tasks or settings.workflow_max_tasks
        limit = min(requested, settings.workflow_max_model_calls - 1)
        state = WorkflowState(execution_id=execution_id, objective=request.objective, plan=None,
                              task_results=[], current_task_index=0, step_count=0, model_calls=0,
                              max_tasks=limit, max_model_calls=settings.workflow_max_model_calls,
                              max_steps=limit + 2, status="running")
        meter = TokenMeter()
        graph = WorkflowGraph(metered(self.provider, meter), settings.workflow_max_context_chars)
        graph.event("workflow.started", state, status="running")

        def elapsed() -> int:
            return (perf_counter_ns() - started) // 1_000_000

        try:
            if requested > settings.workflow_max_tasks:
                raise BudgetExceeded()
            try:
                with tracing_context(enabled=False):
                    async with asyncio.timeout(settings.workflow_timeout_seconds):
                        final = await graph.compile().ainvoke(
                            state, config={"recursion_limit": state["max_steps"] + 1})
            except TimeoutError:
                raise WorkflowTimeout() from None
            except GraphRecursionError:
                raise BudgetExceeded() from None
            if final["status"] != "completed":
                raise InvalidState()
            response = WorkflowRunResponse(execution_id=execution_id, status="completed",
                                          objective=request.objective, plan=final["plan"],
                                          findings=final["task_results"], model_calls=final["model_calls"],
                                          steps_executed=final["step_count"], duration_ms=elapsed(),
                                          token_usage=meter.total())
        except (Exception, asyncio.CancelledError) as exc:
            code = exc.code if isinstance(exc, AppError) else "internal_error"
            if isinstance(exc, asyncio.CancelledError):
                code = "cancelled"
            graph.event("workflow.failed", state, status="failed", error_code=code, duration_ms=elapsed())
            raise
        graph.event("workflow.finished", state, status="completed", duration_ms=response.duration_ms)
        return response
