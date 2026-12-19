from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from app.schemas.api import ErrorDetail, TokenUsage
from app.schemas.workflow import ExecutionPlan, Point, StrictRecord, Summary, TaskID, Title
from app.schemas.studio import Approval
from app.schemas.supervised import VerificationOutput
from app.tools.registry import ToolInfo


class ToolCatalog(StrictRecord):
    tools: list[ToolInfo]


class Evidence(StrictRecord):
    evidence_id: str
    execution_id: UUID
    task_id: TaskID
    tool_call_id: UUID
    source_type: str
    source_title: str
    source_url: str | None
    excerpt: str
    retrieved_at: datetime
    content_hash: str


Refs = Annotated[list[Title], Field(min_length=1, max_length=24)]


class CitedFinding(StrictRecord):
    task_id: TaskID
    summary: Summary
    key_points: list[Point] = Field(min_length=1, max_length=5)
    evidence_ids: Refs
    limitations: list[Point] = Field(max_length=5)
    criteria_met: bool


class ResearchSummary(StrictRecord):
    task_id: TaskID
    summary: Summary
    evidence_ids: Refs


class Section(StrictRecord):
    heading: Title
    content: Summary
    evidence_ids: Refs


class CitedReport(StrictRecord):
    title: Title
    executive_summary: Summary
    sections: list[Section] = Field(min_length=1, max_length=8)
    key_findings: list[Point] = Field(min_length=1, max_length=8)
    conclusion: Summary
    limitations: list[Point] = Field(min_length=1, max_length=8)


class PublishedResearchReport(CitedReport):
    sources: list[Evidence]
    basis: list[Literal["model_generated_analysis", "retrieved_evidence_assisted_analysis",
                        "stored_document_assisted_analysis", "deterministic_tool_results"]]
    review_limitations: list[Point]


class Route(StrictRecord):
    task_id: TaskID


class ToolCall(StrictRecord):
    tool_name: Title
    arguments: dict


class ToolSelection(StrictRecord):
    task_id: TaskID
    calls: list[ToolCall] = Field(min_length=1, max_length=3)


class ToolEvent(StrictRecord):
    tool_call_id: UUID
    task_id: TaskID
    tool_name: str
    duration_ms: int
    status: Literal["completed", "failed"]
    evidence_count: int


class AgentEvent(StrictRecord):
    agent_name: str
    task_id: int | None
    duration_ms: int
    model_calls: int
    # Running totals for the execution after this step, like model_calls.
    token_usage: TokenUsage


class PartialResult(StrictRecord):
    """The tasks a failed run had finished and a reviewer accepted, with the evidence they cite."""

    plan: ExecutionPlan
    findings: list[CitedFinding]
    evidence: list[Evidence]


class StreamEvent(StrictRecord):
    """One progress event. The fields after timestamp depend on the event type."""

    type: Literal["run_started", "step_started", "step_completed", "plan", "evidence", "review",
                  "approval_requested", "approval_decided", "run_completed", "run_failed", "run_cancelled"]
    sequence: int
    execution_id: UUID
    timestamp: datetime
    agent_name: str | None = None
    task_id: int | None = None
    duration_ms: int | None = None
    model_calls: int | None = None
    token_usage: TokenUsage | None = None
    plan: ExecutionPlan | None = None
    evidence: list[Evidence] | None = None
    review: VerificationOutput | None = None
    approval: Approval | None = None
    result: "ResearchResponse | None" = None
    error: ErrorDetail | None = None
    # run_failed only, when at least one task was accepted before the failure.
    partial: PartialResult | None = None


class ResearchResponse(StrictRecord):
    execution_id: UUID
    status: Literal["completed"]
    objective: str
    plan: ExecutionPlan
    research_findings: list[ResearchSummary]
    evidence: list[Evidence]
    analysis_findings: list[CitedFinding]
    verification_results: list[VerificationOutput]
    final_report: PublishedResearchReport
    tool_execution_trace: list[ToolEvent]
    agent_execution_trace: list[AgentEvent]
    model_calls: int
    tool_calls: int
    steps_executed: int
    duration_ms: int
    token_usage: TokenUsage
