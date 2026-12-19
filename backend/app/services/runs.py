import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from uuid import UUID

from app.core.config import Settings
from app.core.errors import RunInterrupted, RunNotFound, StudioError
from app.core.limits import ModelSlots
from app.core.security import TOKEN_PRINCIPAL, Principal
from app.providers.base import ModelProvider
from app.schemas.api import ErrorDetail
from app.schemas.research import StreamEvent
from app.schemas.runs import RunStatus, RunSummary
from app.schemas.studio import Approval, RequestedCall, SavedRunRequest
from app.schemas.workflow import WorkflowRunRequest
from app.services.knowledge import KnowledgeBase
from app.services.research import TERMINAL, RunOptions, report_research, require_tools, sse
from app.storage.runs import RunStore
from app.storage.studio import StudioStore
from app.tools.network import registry

logger = logging.getLogger("orchiraa.runs")
STATUS: dict[str, RunStatus] = {"run_completed": "completed", "run_failed": "failed", "run_cancelled": "cancelled"}


class LiveRun:
    def __init__(self):
        self.task: asyncio.Task | None = None
        self.changed = asyncio.Event()

    def notify(self) -> None:
        """Wake every current reader. Later readers wait on a fresh event."""
        self.changed.set()
        self.changed = asyncio.Event()


class Approvals:
    """Pending approval requests and the runs waiting on them."""

    def __init__(self, store: StudioStore, timeout: float):
        self.store = store
        self.timeout = timeout
        self.waiters: dict[UUID, asyncio.Future] = {}

    def open(self, run_id: UUID, task_id: int, calls: list[RequestedCall]) -> Approval:
        return self.store.open_approval(run_id, task_id, calls)

    async def wait(self, approval_id: UUID) -> Approval:
        future = self.waiters[approval_id] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(self.timeout):
                return await future
        except TimeoutError:
            return self._close(approval_id)
        except asyncio.CancelledError:
            self._close(approval_id)
            raise
        finally:
            self.waiters.pop(approval_id, None)

    def decide(self, approval_id: UUID, approve: bool, actor: str) -> Approval:
        approval = self.store.decide(approval_id, "approved" if approve else "rejected", actor)
        future = self.waiters.get(approval_id)
        if future and not future.done():
            future.set_result(approval)
        return approval

    def _close(self, approval_id: UUID) -> Approval:
        try:
            return self.store.decide(approval_id, "expired", None)
        except StudioError:
            # An operator decided in the same moment. The decision stands.
            return self.store.approval(approval_id)


class RunManager:
    """Runs research in the background. Readers can join, leave and rejoin without affecting a run."""

    def __init__(self, store: RunStore, settings: Settings, slots: ModelSlots, knowledge: KnowledgeBase | None = None):
        self.store = store
        self.settings = settings
        self.slots = slots
        self.knowledge = knowledge
        self.studio = StudioStore(store.db)
        self.approvals = Approvals(self.studio, settings.approval_timeout_seconds)
        self.live: dict[UUID, LiveRun] = {}
        self.closing = False
        # Runs still marked as running belong to a backend that stopped without finishing them.
        for run_id in store.running():
            self._interrupt(run_id)
        self.studio.expire_pending()

    def start(self, run_id: UUID, body: SavedRunRequest, provider: ModelProvider,
              principal: Principal = TOKEN_PRINCIPAL) -> RunSummary:
        """Start a run owned by the principal. Its document tools search only what the principal may see."""
        template = self.studio.template(body.template_id) if body.template_id else None
        request = WorkflowRunRequest(objective=body.objective,
                                     max_tasks=body.max_tasks or (template.max_tasks if template else None))
        options = RunOptions(guidance=self.studio.guidance(), gate=self.approvals, **({} if template is None else dict(
            tools=template.tools, max_revisions=template.max_revisions, approval=template.approval)))
        tools = registry(self.settings, self.knowledge, principal.scope).switched_off(self.studio.disabled_tools())
        require_tools(tools, options.tools)
        self.slots.take()
        try:
            self.store.create(run_id, request.objective, request.max_tasks,
                              template.template_id if template else None, template.name if template else None,
                              principal.owner)
        except BaseException:
            self.slots.give_back()
            raise
        live = self.live[run_id] = LiveRun()
        live.task = asyncio.create_task(self._execute(run_id, request, provider, options, tools, principal.owner))
        # A callback also settles a run that was cancelled before its task first ran.
        live.task.add_done_callback(lambda task: self._settle(run_id, task))
        return self.get(run_id)

    def get(self, run_id: UUID, scope: str | None = None) -> RunSummary:
        """The run, if the scope may see it. Someone else's run is reported as not found."""
        run = self.store.get(run_id, scope)
        if run is None:
            raise RunNotFound()
        return run

    async def cancel(self, run_id: UUID, scope: str | None = None) -> RunSummary:
        """Stop an active run. A finished run is returned unchanged."""
        self.get(run_id, scope)
        live = self.live.get(run_id)
        if live:
            live.task.cancel()
            await asyncio.wait({live.task})
        return self.get(run_id)

    async def follow(self, run_id: UUID, after: int, heartbeat: float = 15) -> AsyncIterator[str]:
        """Yield saved events after a sequence number, then new ones until the run ends."""
        while True:
            # Take the signal before reading, so an event saved in between cannot be missed.
            live = self.live.get(run_id)
            changed = live.changed if live else None
            for item in self.store.events(run_id, after):
                after = item.sequence
                yield sse(*item)
                if item.type in TERMINAL:
                    return
            if changed is None:
                return
            try:
                await asyncio.wait_for(changed.wait(), heartbeat)
            except TimeoutError:
                yield ": keep-alive\n\n"

    async def close(self) -> None:
        self.closing = True
        tasks = [live.task for live in self.live.values()]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.wait(tasks)
        self.store.close()

    async def _execute(self, run_id: UUID, body: WorkflowRunRequest, provider: ModelProvider,
                       options: RunOptions, tools, owner: str | None = None) -> None:
        results = []

        def publish(event: StreamEvent) -> None:
            self._save(event)
            if event.type == "run_completed":
                results.append(event.result)

        await report_research(provider, self.settings, tools, run_id, body, publish, options)
        if results and self.knowledge is not None:
            # The run is already saved as completed. Memory is best effort and still holds the model slot.
            try:
                await self.knowledge.remember(run_id, body.objective, results[0].final_report, owner)
            except Exception as exc:
                logger.warning("memory.index_failed", extra={"fields": {
                    "execution_id": str(run_id), "error_code": getattr(exc, "code", type(exc).__name__)}})

    def _save(self, event: StreamEvent) -> None:
        self.store.append(event, STATUS.get(event.type, "running"))
        self.live[event.execution_id].notify()

    def _settle(self, run_id: UUID, task: asyncio.Task) -> None:
        """Close the record of a run that ended without a final event, then release its slot."""
        if not task.cancelled() and task.exception():
            self._storage_failed(run_id, task.exception())
        try:
            run = self.store.get(run_id)
            if run and run.status == "running":
                if task.cancelled() and not self.closing:
                    self._end(run_id, "run_cancelled", "cancelled")
                else:
                    self._interrupt(run_id)
        except sqlite3.Error as exc:
            self._storage_failed(run_id, exc)
        finally:
            self.slots.give_back()
            self.live.pop(run_id).notify()

    def _interrupt(self, run_id: UUID) -> None:
        self._end(run_id, "run_failed", "interrupted", error=ErrorDetail(
            code=RunInterrupted.code, message=RunInterrupted.message, request_id=run_id))

    def _end(self, run_id: UUID, kind: str, status: RunStatus, **fields) -> None:
        self.store.append(StreamEvent(type=kind, sequence=self.store.last_sequence(run_id) + 1, execution_id=run_id,
                                      timestamp=datetime.now(timezone.utc), **fields), status)

    @staticmethod
    def _storage_failed(run_id: UUID, exc: BaseException) -> None:
        logger.error("run.storage_failed", extra={"fields": {
            "execution_id": str(run_id), "exception_type": type(exc).__name__}})
