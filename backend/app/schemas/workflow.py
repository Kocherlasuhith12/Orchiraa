from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.api import RunRequest, TokenUsage


NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Title = Annotated[NonBlank, Field(max_length=160)]
Instruction = Annotated[NonBlank, Field(max_length=1000)]
Objective = Annotated[NonBlank, Field(max_length=8000)]
Summary = Annotated[NonBlank, Field(max_length=1600)]
Point = Annotated[NonBlank, Field(max_length=320)]
TaskID = Annotated[int, Field(ge=1, le=16)]


class StrictRecord(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", hide_input_in_errors=True)


class PlanTask(StrictRecord):
    task_id: TaskID
    title: Title
    instruction: Instruction
    completion_criteria: Instruction


class ExecutionPlan(StrictRecord):
    objective: Objective
    tasks: list[PlanTask] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def ordered_ids(self) -> Self:
        if [task.task_id for task in self.tasks] != list(range(1, len(self.tasks) + 1)):
            raise ValueError("Tasks must be numbered consecutively from one")
        return self


class AnalystOutput(StrictRecord):
    task_id: TaskID
    summary: Summary
    key_points: list[Point] = Field(min_length=1, max_length=5)
    criteria_met: bool


class TaskFinding(AnalystOutput):
    title: Title
    model: Annotated[NonBlank, Field(max_length=200)]
    duration_ms: int = Field(ge=0)
    basis: Literal["model_generated_analysis"] = "model_generated_analysis"


class WorkflowRunRequest(RunRequest):
    max_tasks: TaskID | None = Field(default=None, strict=True)


class WorkflowRunResponse(StrictRecord):
    execution_id: UUID
    status: Literal["completed"]
    objective: Objective
    plan: ExecutionPlan
    findings: list[TaskFinding] = Field(min_length=1, max_length=16)
    steps_executed: int = Field(ge=3)
    model_calls: int = Field(ge=2)
    duration_ms: int = Field(ge=0)
    token_usage: TokenUsage
