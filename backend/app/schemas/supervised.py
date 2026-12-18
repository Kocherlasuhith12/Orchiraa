from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.api import TokenUsage
from app.schemas.workflow import ExecutionPlan, Objective, Point, StrictRecord, Summary, TaskFinding, TaskID, Title

Action = Literal["analyze_task", "verify_task", "revise_task", "generate_report"]
Points = Annotated[list[Point], Field(max_length=5)]


class SupervisorDecision(StrictRecord):
    action: Action
    task_id: TaskID | None
    decision_summary: Point

    @model_validator(mode="after")
    def check_target(self) -> Self:
        if (self.action == "generate_report") != (self.task_id is None):
            raise ValueError("Only a report decision has a null target")
        return self


class CriterionAssessment(StrictRecord):
    assessment: Point
    met: bool


class VerificationOutput(StrictRecord):
    task_id: TaskID
    verdict: Literal["accepted", "revision_required"]
    criteria_results: list[CriterionAssessment] = Field(min_length=1, max_length=5)
    issues: Points
    revision_instruction: Point | None
    limitations: Points

    @model_validator(mode="after")
    def check_verdict(self) -> Self:
        if self.verdict == "accepted":
            if self.revision_instruction is not None or self.issues or not all(c.met for c in self.criteria_results):
                raise ValueError("Acceptance requires met criteria and no outstanding issues")
        elif not self.revision_instruction or not self.issues:
            raise ValueError("Revision requires a specific issue and instruction")
        return self


class ReportSection(StrictRecord):
    heading: Title
    content: Summary
    related_task_ids: list[TaskID] = Field(min_length=1, max_length=8)


class FinalReport(StrictRecord):
    title: Title
    executive_summary: Summary
    sections: list[ReportSection] = Field(min_length=1, max_length=8)
    key_findings: list[Point] = Field(min_length=1, max_length=8)
    conclusion: Summary
    limitations: list[Point] = Field(min_length=1, max_length=8)


class PublishedReport(FinalReport):
    basis: Literal["model_generated_analysis"] = "model_generated_analysis"
    review_limitations: list[Point] = Field(max_length=40)


class TraceEvent(StrictRecord):
    sequence_number: int
    agent_name: Literal["planner", "supervisor", "analyst", "verification", "report", "finalizer"]
    task_id: TaskID | None
    event_type: Literal["agent_completed", "agent_failed", "task_accepted", "revision_requested", "workflow_completed"]
    status: Literal["completed", "failed"]
    duration_ms: int
    model_calls: int
    timestamp: datetime


class SupervisedResponse(StrictRecord):
    execution_id: UUID
    objective: Objective
    status: Literal["completed"]
    plan: ExecutionPlan
    findings: list[TaskFinding] = Field(min_length=1, max_length=8)
    verification_results: list[VerificationOutput] = Field(min_length=1, max_length=32)
    final_report: PublishedReport
    execution_trace: list[TraceEvent] = Field(min_length=1, max_length=129)
    steps_executed: int
    model_calls: int
    revisions_performed: int
    duration_ms: int
    token_usage: TokenUsage
