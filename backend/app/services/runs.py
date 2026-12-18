import asyncio
import logging
import sqlite3
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from uuid import UUID

from app.core.config import Settings
from app.core.errors import RunInterrupted, RunNotFound
from app.core.limits import ModelSlots
from app.providers.base import ModelProvider
from app.schemas.api import ErrorDetail
from app.schemas.research import StreamEvent
from app.schemas.runs import RunStatus, RunSummary
from app.schemas.workflow import WorkflowRunRequest
from app.services.knowledge import KnowledgeBase
from app.services.research import TERMINAL, report_research, sse
from app.storage.runs import RunStore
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


class RunManager:
    """Runs research in the background. Readers can join, leave and rejoin without affecting a run."""

    def __init__(self, store: RunStore, settings: Settings, slots: ModelSlots, knowledge: KnowledgeBase | None = None):
        self.store = store
        self.settings = settings
        self.slots = slots
        self.knowledge = knowledge
        self.live: dict[UUID, LiveRun] = {}
        self.closing = False
        # Runs still marked as running belong to a backend that stopped without finishing them.
        for run_id in store.running():
            self._interrupt(run_id)

    def start(self, run_id: UUID, body: WorkflowRunRequest, provider: ModelProvider) -> RunSummary:
        self.slots.take()
        try:
            self.store.create(run_id, body.objective, body.max_tasks)
        except BaseException:
            self.slots.give_back()
            raise
        live = self.live[run_id] = LiveRun()
        live.task = asyncio.create_task(self._execute(run_id, body, provider))
        # A callback also settles a run that was cancelled before its task first ran.
        live.task.add_done_callback(lambda task: self._settle(run_id, task))
        return self.get(run_id)

    def get(self, run_id: UUID) -> RunSummary:
        run = self.store.get(run_id)
        if run is None:
            raise RunNotFound()
        return run

    async def cancel(self, run_id: UUID) -> RunSummary:
        """Stop an active run. A finished run is returned unchanged."""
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

    async def _execute(self, run_id: UUID, body: WorkflowRunRequest, provider: ModelProvider) -> None:
        results = []

        def publish(event: StreamEvent) -> None:
            self._save(event)
            if event.type == "run_completed":
                results.append(event.result)

        await report_research(provider, self.settings, registry(self.settings, self.knowledge), run_id, body, publish)
        if results and self.knowledge is not None:
            # The run is already saved as completed. Memory is best effort and still holds the model slot.
            try:
                await self.knowledge.remember(run_id, body.objective, results[0].final_report)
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
