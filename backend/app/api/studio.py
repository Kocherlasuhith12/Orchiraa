"""Workflow templates, agent guidance and approvals of tool calls."""
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.access import ADMIN, OPERATOR, VIEWER, audit
from app.api.routes import Runs, knowledge_of, tools_of
from app.core.errors import StudioError
from app.schemas.api import ErrorResponse
from app.schemas.studio import (AgentList, AgentProfile, Approval, ApprovalList, ApprovalStatus, Decision, GuidanceBody,
                                Template, TemplateBody, TemplateList, ToolSwitch)
from app.tools.network import registry
from app.tools.registry import ToolInfo

router = APIRouter()
ERRORS = {code: {"model": ErrorResponse} for code in (403, 404, 409, 415, 422)}


def known_tools(request: Request, body: TemplateBody) -> None:
    names = {tool.name for tool in registry(request.app.state.settings, knowledge_of(request)).describe()}
    if body.tools is not None and not set(body.tools) <= names:
        raise StudioError("template_tools_invalid")


@router.get("/api/v1/templates", dependencies=[VIEWER], responses=ERRORS)
async def list_templates(runs: Runs) -> TemplateList:
    return TemplateList(templates=runs.studio.templates())


@router.get("/api/v1/templates/{template_id}", dependencies=[VIEWER], responses=ERRORS)
async def get_template(template_id: UUID, runs: Runs) -> Template:
    return runs.studio.template(template_id)


@router.post("/api/v1/templates", status_code=201, dependencies=[ADMIN], responses=ERRORS)
async def create_template(body: TemplateBody, request: Request, runs: Runs) -> Template:
    """Save a configuration of the research pipeline: tools, task limit, revisions and approval policy."""
    known_tools(request, body)
    template = runs.studio.save_template(body)
    audit(request, "template.created", "success", str(template.template_id), approval=template.approval)
    return template


@router.put("/api/v1/templates/{template_id}", dependencies=[ADMIN], responses=ERRORS)
async def update_template(template_id: UUID, body: TemplateBody, request: Request, runs: Runs) -> Template:
    known_tools(request, body)
    template = runs.studio.save_template(body, template_id)
    audit(request, "template.updated", "success", str(template_id), approval=template.approval)
    return template


@router.delete("/api/v1/templates/{template_id}", status_code=204, dependencies=[ADMIN], responses=ERRORS)
async def delete_template(template_id: UUID, request: Request, runs: Runs) -> Response:
    runs.studio.delete_template(template_id)
    audit(request, "template.deleted", "success", str(template_id))
    return Response(status_code=204)


@router.get("/api/v1/agents", dependencies=[VIEWER], responses=ERRORS)
async def list_agents(runs: Runs) -> AgentList:
    """The six agents of the research graph, the steps each runs, and any standing guidance."""
    return AgentList(agents=runs.studio.agents())


@router.put("/api/v1/agents/{name}", dependencies=[ADMIN], responses=ERRORS)
async def set_guidance(name: str, body: GuidanceBody, request: Request, runs: Runs) -> AgentProfile:
    """Set guidance added to this agent's instructions in later saved runs. An empty string removes it."""
    profile = runs.studio.set_guidance(name, body.guidance, request.state.principal.actor)
    # The guidance itself is prompt text, so only its length is recorded.
    audit(request, "agent.guidance_changed", "success", name, characters=len(body.guidance))
    return profile


@router.put("/api/v1/tools/{name}", dependencies=[ADMIN], responses=ERRORS)
async def switch_tool(name: str, body: ToolSwitch, request: Request, runs: Runs) -> ToolInfo:
    """Switch a research tool on or off for runs that start later. Runs already going keep their tools."""
    if name not in {tool.name for tool in registry(request.app.state.settings, knowledge_of(request)).describe()}:
        raise StudioError("tool_not_found")
    runs.studio.set_tool(name, body.enabled, request.state.principal.actor)
    audit(request, "tool.switched", "success", name, enabled=body.enabled)
    return next(tool for tool in tools_of(request).describe() if tool.name == name)


@router.get("/api/v1/approvals", dependencies=[VIEWER], responses=ERRORS)
async def list_approvals(request: Request, runs: Runs, status: ApprovalStatus | None = None,
                         limit: Annotated[int, Query(ge=1, le=200)] = 50) -> ApprovalList:
    """Requests to run tool calls, newest first. Accounts that are not administrators see their own runs' only."""
    return ApprovalList(approvals=runs.studio.approvals(status, limit, request.state.principal.scope))


@router.post("/api/v1/approvals/{approval_id}", dependencies=[OPERATOR], responses=ERRORS)
async def decide(approval_id: UUID, body: Decision, request: Request, runs: Runs) -> Approval:
    """Approve or reject a pending request. The waiting run continues or fails with approval_rejected."""
    scope = request.state.principal.scope
    if scope is not None and runs.store.owner(runs.studio.approval(approval_id).run_id) != scope:
        # Someone else's request answers as missing, so its existence is not revealed.
        raise StudioError("approval_not_found")
    approval = runs.approvals.decide(approval_id, body.decision == "approve", request.state.principal.actor)
    audit(request, "approval.decided", "success", str(approval_id), decision=approval.status,
          run_id=str(approval.run_id))
    return approval
