from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas.api import TokenUsage
from app.schemas.workflow import StrictRecord

RunStatus = Literal["running", "completed", "failed", "cancelled", "interrupted"]


class RunSummary(StrictRecord):
    run_id: UUID
    objective: str
    max_tasks: int | None
    status: RunStatus
    created_at: datetime
    finished_at: datetime | None
    # Latest measured totals. None while no step has finished, and for runs saved before 0.9.0.
    token_usage: TokenUsage | None = None
    # The template the run started from, as named then. None for runs without one.
    template_id: UUID | None = None
    template_name: str | None = None


class RunList(StrictRecord):
    runs: list[RunSummary]
