import json
import sqlite3
from datetime import datetime, timezone
from uuid import UUID, uuid4

from app.core.errors import StudioError
from app.schemas.studio import AgentProfile, Approval, RequestedCall, Template, TemplateBody

# The six agents of the research graph and the graph steps each one runs.
AGENTS: dict[str, tuple[str, str, list[str]]] = {
    "planner": ("Planner", "Turns the objective into numbered research tasks with completion criteria.", ["planner"]),
    "supervisor": ("Supervisor", "Chooses the next pending task and keeps the run inside its budgets.", ["supervisor"]),
    "research": ("Research", "Selects read-only tool calls, then summarizes the evidence they return.",
                 ["research_select", "executor", "research_summarize"]),
    "analyst": ("Analyst", "Interprets a task's evidence into a cited finding with its limitations.", ["analyst"]),
    "verification": ("Verification", "Checks each finding against its cited excerpts and asks for revisions.",
                     ["verification"]),
    "report": ("Report", "Writes the final cited report from accepted findings.", ["report", "finalizer"]),
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


class StudioStore:
    """Templates, agent guidance and approvals. Shares the run database connection."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db

    # Templates

    def templates(self) -> list[Template]:
        rows = self.db.execute("SELECT template_id, name, config, created_at, updated_at FROM templates ORDER BY name")
        return [self._template(row) for row in rows]

    def template(self, template_id: UUID) -> Template:
        row = self.db.execute("SELECT template_id, name, config, created_at, updated_at FROM templates "
                              "WHERE template_id = ?", (str(template_id),)).fetchone()
        if row is None:
            raise StudioError("template_not_found")
        return self._template(row)

    def save_template(self, body: TemplateBody, template_id: UUID | None = None) -> Template:
        config = body.model_dump_json(exclude={"name"})
        try:
            with self.db:
                if template_id is None:
                    template_id = uuid4()
                    self.db.execute("INSERT INTO templates (template_id, name, config, created_at, updated_at) "
                                    "VALUES (?, ?, ?, ?, ?)", (str(template_id), body.name, config, now(), now()))
                elif not self.db.execute("UPDATE templates SET name = ?, config = ?, updated_at = ? WHERE template_id = ?",
                                         (body.name, config, now(), str(template_id))).rowcount:
                    raise StudioError("template_not_found")
        except sqlite3.IntegrityError:
            raise StudioError("template_name_taken") from None
        return self.template(template_id)

    def delete_template(self, template_id: UUID) -> None:
        with self.db:
            if not self.db.execute("DELETE FROM templates WHERE template_id = ?", (str(template_id),)).rowcount:
                raise StudioError("template_not_found")

    # Agent guidance

    def agents(self) -> list[AgentProfile]:
        saved = {row[0]: row[1:] for row in self.db.execute(
            "SELECT agent, guidance, updated_at, updated_by FROM agent_guidance")}
        profiles = []
        for name, (title, description, steps) in AGENTS.items():
            guidance, updated, by = saved.get(name, ("", None, None))
            profiles.append(AgentProfile(name=name, title=title, description=description, steps=steps,
                                         guidance=guidance, updated_by=by,
                                         updated_at=datetime.fromisoformat(updated) if updated else None))
        return profiles

    def guidance(self) -> dict[str, str]:
        """Each agent's current guidance, read once when a run starts."""
        return {row[0]: row[1] for row in self.db.execute("SELECT agent, guidance FROM agent_guidance") if row[1]}

    def set_guidance(self, agent: str, guidance: str, actor: str) -> AgentProfile:
        if agent not in AGENTS:
            raise StudioError("agent_not_found")
        with self.db:
            self.db.execute("INSERT INTO agent_guidance (agent, guidance, updated_at, updated_by) VALUES (?, ?, ?, ?) "
                            "ON CONFLICT (agent) DO UPDATE SET guidance = excluded.guidance, "
                            "updated_at = excluded.updated_at, updated_by = excluded.updated_by",
                            (agent, guidance, now(), actor))
        return next(profile for profile in self.agents() if profile.name == agent)

    # Tool switches

    def disabled_tools(self) -> set[str]:
        """Tools an administrator switched off, read once when a run starts."""
        return {row[0] for row in self.db.execute("SELECT tool FROM tool_settings WHERE enabled = 0")}

    def set_tool(self, tool: str, enabled: bool, actor: str) -> None:
        with self.db:
            self.db.execute("INSERT INTO tool_settings (tool, enabled, updated_at, updated_by) VALUES (?, ?, ?, ?) "
                            "ON CONFLICT (tool) DO UPDATE SET enabled = excluded.enabled, "
                            "updated_at = excluded.updated_at, updated_by = excluded.updated_by",
                            (tool, int(enabled), now(), actor))

    # Approvals

    def open_approval(self, run_id: UUID, task_id: int, calls: list[RequestedCall]) -> Approval:
        approval_id = uuid4()
        with self.db:
            self.db.execute("INSERT INTO approvals (approval_id, run_id, task_id, calls, status, created_at) "
                            "VALUES (?, ?, ?, ?, 'pending', ?)",
                            (str(approval_id), str(run_id), task_id,
                             json.dumps([call.model_dump() for call in calls]), now()))
        return self.approval(approval_id)

    def approval(self, approval_id: UUID) -> Approval:
        row = self.db.execute(f"SELECT {APPROVAL_COLUMNS} FROM approvals WHERE approval_id = ?",
                              (str(approval_id),)).fetchone()
        if row is None:
            raise StudioError("approval_not_found")
        return self._approval(row)

    def approvals(self, status: str | None, limit: int, scope: str | None = None) -> list[Approval]:
        """Newest first. A scope keeps only requests from that owner's runs; None keeps everyone's."""
        rows = self.db.execute(f"SELECT {APPROVAL_COLUMNS} FROM approvals WHERE (? IS NULL OR status = ?) AND "
                               "(? IS NULL OR run_id IN (SELECT run_id FROM runs WHERE owner = ?)) "
                               "ORDER BY position DESC LIMIT ?", (status, status, scope, scope, limit))
        return [self._approval(row) for row in rows]

    def decide(self, approval_id: UUID, status: str, actor: str | None) -> Approval:
        """Settle a pending request. Only the first decision counts."""
        with self.db:
            changed = self.db.execute("UPDATE approvals SET status = ?, decided_at = ?, decided_by = ? "
                                      "WHERE approval_id = ? AND status = 'pending'",
                                      (status, now(), actor, str(approval_id))).rowcount
        approval = self.approval(approval_id)
        if not changed:
            raise StudioError("approval_not_pending")
        return approval

    def expire_pending(self) -> None:
        """A request left pending belongs to a run that a stopped backend can no longer continue."""
        with self.db:
            self.db.execute("UPDATE approvals SET status = 'expired', decided_at = ? WHERE status = 'pending'", (now(),))

    @staticmethod
    def _template(row: tuple) -> Template:
        template_id, name, config, created, updated = row
        return Template(template_id=UUID(template_id), name=name, **json.loads(config),
                        created_at=datetime.fromisoformat(created), updated_at=datetime.fromisoformat(updated))

    @staticmethod
    def _approval(row: tuple) -> Approval:
        approval_id, run_id, task_id, calls, status, created, decided, by = row
        return Approval(approval_id=UUID(approval_id), run_id=UUID(run_id), task_id=task_id,
                        calls=[RequestedCall(**call) for call in json.loads(calls)], status=status,
                        created_at=datetime.fromisoformat(created),
                        decided_at=datetime.fromisoformat(decided) if decided else None, decided_by=by)


APPROVAL_COLUMNS = "approval_id, run_id, task_id, calls, status, created_at, decided_at, decided_by"
