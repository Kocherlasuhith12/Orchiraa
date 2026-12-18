"""Workflow templates, agent guidance and human approval of tool calls."""
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.workflow import StrictRecord, TaskID, WorkflowRunRequest

ApprovalPolicy = Literal["none", "network", "always"]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired"]
Name = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=80)]
Text = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=400)]
Guidance = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=600)]
ToolName = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-z_]{1,40}$")]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class TemplateBody(Body):
    """A saved configuration of the research pipeline. The graph's shape stays fixed; its settings change."""

    name: Name
    description: Text = ""
    objective: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, max_length=8000)] = ""
    max_tasks: TaskID | None = Field(default=None, strict=True)
    # None offers every available tool. A list offers only those tools.
    tools: list[ToolName] | None = Field(default=None, max_length=16)
    max_revisions: int = Field(default=1, ge=0, le=2, strict=True)
    approval: ApprovalPolicy = "none"

    @field_validator("tools")
    @classmethod
    def distinct(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and len(set(value)) != len(value):
            raise ValueError("List each tool once")
        return value


class Template(StrictRecord):
    template_id: UUID
    name: str
    description: str
    objective: str
    max_tasks: int | None
    tools: list[str] | None
    max_revisions: int
    approval: ApprovalPolicy
    created_at: datetime
    updated_at: datetime


class TemplateList(StrictRecord):
    templates: list[Template]


class SavedRunRequest(WorkflowRunRequest):
    template_id: UUID | None = None


class AgentProfile(StrictRecord):
    name: str
    title: str
    description: str
    steps: list[str]
    guidance: str
    updated_at: datetime | None
    updated_by: str | None


class AgentList(StrictRecord):
    agents: list[AgentProfile]


class GuidanceBody(Body):
    guidance: Guidance


class RequestedCall(StrictRecord):
    tool_name: str
    arguments: dict[str, Any]
    network: bool


class Approval(StrictRecord):
    approval_id: UUID
    run_id: UUID
    task_id: int
    calls: list[RequestedCall]
    status: ApprovalStatus
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None


class ApprovalList(StrictRecord):
    approvals: list[Approval]


class Decision(Body):
    decision: Literal["approve", "reject"]


class Registration(Body):
    username: Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Za-z0-9._-]{3,64}$")]
    password: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=256)]
