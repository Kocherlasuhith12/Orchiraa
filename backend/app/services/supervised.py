import asyncio
import logging
from time import perf_counter_ns
from uuid import UUID

from langgraph.errors import GraphRecursionError
from langsmith import tracing_context

from app.core.config import Settings
from app.core.errors import AppError, BudgetExceeded, InvalidState, WorkflowTimeout
from app.orchestration.supervised import SupervisedGraph, SupervisedRun
from app.providers.base import ModelProvider
from app.schemas.supervised import SupervisedResponse
from app.schemas.workflow import WorkflowRunRequest
from app.services.usage import TokenMeter, metered


class SupervisedService:
    def __init__(self, provider: ModelProvider, settings: Settings):
        self.provider = provider
        self.settings = settings

    async def run(self, request: WorkflowRunRequest, execution_id: UUID) -> SupervisedResponse:
        start = perf_counter_ns()
        limit = request.max_tasks or self.settings.supervisor_max_tasks
        s = SupervisedRun(execution_id, request.objective, limit, self.settings)
        logger = logging.getLogger("orchiraa.supervised")

        def event(name: str, status: str, **metadata) -> None:
            logger.info(name, extra={"fields": {
                "execution_id": str(execution_id), "status": status, "model_calls": s.calls,
                "steps_executed": s.steps, "duration_ms": (perf_counter_ns() - start) // 1_000_000,
                **metadata,
            }})

        event("supervised.started", "running")
        try:
            response = await self._execute(s, start)
        except (Exception, asyncio.CancelledError) as exc:
            code = exc.code if isinstance(exc, AppError) else "internal_error"
            if isinstance(exc, asyncio.CancelledError):
                code = "cancelled"
            event("supervised.failed", "failed", error_code=code)
            raise
        event("supervised.finished", "completed")
        return response

    async def _execute(self, s: SupervisedRun, start: int) -> SupervisedResponse:
        if s.max_tasks > self.settings.supervisor_max_tasks:
            raise BudgetExceeded()
        s.reserve(1, 0)
        meter = TokenMeter()
        try:
            with tracing_context(enabled=False):
                async with asyncio.timeout(self.settings.supervisor_timeout_seconds):
                    result = await SupervisedGraph(metered(self.provider, meter), s).compile().ainvoke(
                        {"run": s}, config={"recursion_limit": self.settings.supervisor_max_steps + 1})
        except TimeoutError:
            raise WorkflowTimeout() from None
        except GraphRecursionError:
            raise BudgetExceeded() from None
        if result["run"].status != "completed" or s.report is None:
            raise InvalidState()
        return SupervisedResponse(execution_id=s.execution_id, objective=s.objective, status="completed",
            plan=s.plan, findings=s.accepted(), final_report=s.report, execution_trace=s.trace,
            verification_results=[r for item in s.tasks.values() for r in item.reviews],
            steps_executed=s.steps, model_calls=s.calls, revisions_performed=sum(t.revisions for t in s.tasks.values()),
            duration_ms=(perf_counter_ns()-start)//1_000_000, token_usage=meter.total())
