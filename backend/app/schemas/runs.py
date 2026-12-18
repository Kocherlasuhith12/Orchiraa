from datetime import datetime
from typing import Literal
from uuid import UUID

from app.schemas.workflow import StrictRecord

RunStatus = Literal["running", "completed", "failed", "cancelled", "interrupted"]


class RunSummary(StrictRecord):
    run_id: UUID
    objective: str
    max_tasks: int | None
    status: RunStatus
    created_at: datetime
    finished_at: datetime | None


class RunList(StrictRecord):
    runs: list[RunSummary]
