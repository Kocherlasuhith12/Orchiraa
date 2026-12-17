from typing import Literal, TypedDict
from uuid import UUID

from app.schemas.workflow import ExecutionPlan, TaskFinding


class WorkflowState(TypedDict):
    execution_id: UUID
    objective: str
    plan: ExecutionPlan | None
    task_results: list[TaskFinding]
    current_task_index: int
    step_count: int
    model_calls: int
    max_tasks: int
    max_model_calls: int
    max_steps: int
    status: Literal["running", "completed"]
