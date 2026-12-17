import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from time import perf_counter_ns
from typing import Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.agents.analyst import AnalystAgent
from app.agents.planner import PlannerAgent
from app.agents.supervised import ReportAgent, SupervisorAgent, VerificationAgent
from app.core.config import Settings
from app.core.errors import BudgetExceeded, InvalidState, RevisionExhausted, TransitionInvalid
from app.providers.base import ModelProvider
from app.schemas.supervised import Action, PublishedReport, SupervisorDecision, TraceEvent, VerificationOutput
from app.schemas.workflow import ExecutionPlan, PlanTask, TaskFinding

logger = logging.getLogger("orchiraa.supervised")
Stage = Literal["pending", "analyzed", "revision_required", "accepted"]


def required_calls(tasks: int, revisions: int) -> int:
    # Plan once, dispatch each unit of work, dispatch the report, generate it.
    return 3 + 4 * tasks * (1 + revisions)


@dataclass
class TaskState:
    task: PlanTask
    stage: Stage = "pending"
    finding: TaskFinding | None = None
    revisions: int = 0
    reviews: list[VerificationOutput] = field(default_factory=list)


@dataclass
class SupervisedRun:
    execution_id: UUID
    objective: str
    max_tasks: int
    limits: Settings
    plan: ExecutionPlan | None = None
    tasks: dict[int, TaskState] = field(default_factory=dict)
    decision: SupervisorDecision | None = None
    report: PublishedReport | None = None
    trace: list[TraceEvent] = field(default_factory=list)
    steps: int = 0
    calls: int = 0
    current_agent: str = ""
    current_task_id: int | None = None
    status: Literal["running", "completed"] = "running"

    def reserve(self, count: int, revisions: int) -> None:
        minimum = required_calls(count, 0)
        worst_case = minimum + 4 * count * revisions
        if worst_case > self.limits.supervisor_max_model_calls or worst_case + 1 > self.limits.supervisor_max_steps:
            raise BudgetExceeded()

    def dispatch(self) -> None:
        if self.calls >= self.limits.supervisor_max_model_calls:
            raise BudgetExceeded()
        self.calls += 1

    def allowed(self) -> list[tuple[Action, int | None]]:
        if not self.plan or list(self.tasks) != [t.task_id for t in self.plan.tasks]:
            raise InvalidState()
        options: list[tuple[Action, int | None]] = []
        for i, item in self.tasks.items():
            if item.stage == "pending":
                options.append(("analyze_task", i))
            elif item.stage == "analyzed":
                options.append(("verify_task", i))
            elif item.stage == "revision_required":
                if item.revisions >= self.limits.supervisor_max_revisions_per_task:
                    raise RevisionExhausted()
                options.append(("revise_task", i))
        return options or [("generate_report", None)]

    def accepted(self) -> list[TaskFinding]:
        if self.allowed() != [("generate_report", None)]:
            raise TransitionInvalid()
        findings = []
        for i, item in self.tasks.items():
            if (item.task != self.plan.tasks[i - 1] or item.stage != "accepted" or item.finding is None
                    or item.finding.task_id != i or item.finding.title != item.task.title
                    or not item.finding.criteria_met or len(item.reviews) != item.revisions + 1
                    or not all(review.task_id == i for review in item.reviews)
                    or any(r.verdict != "revision_required" for r in item.reviews[:-1])
                    or item.reviews[-1].verdict != "accepted"):
                raise InvalidState()
            findings.append(item.finding)
        return findings


class Channel(TypedDict):
    run: SupervisedRun


class SupervisedGraph:
    def __init__(self, provider: ModelProvider, run: SupervisedRun):
        self.run = run
        self.context = run.limits.supervisor_max_context_chars
        self.planner = PlannerAgent(provider)
        self.analyst = AnalystAgent(provider)
        self.supervisor = SupervisorAgent(provider, self.context, run.dispatch)
        self.verifier = VerificationAgent(provider, self.context, run.dispatch)
        self.reporter = ReportAgent(provider, self.context, run.dispatch)

    async def plan(self):
        s = self.run
        plan = await self.planner.run(s.objective, s.max_tasks, self.context, s.dispatch)
        s.reserve(len(plan.tasks), s.limits.supervisor_max_revisions_per_task)
        s.plan = plan
        s.tasks = {task.task_id: TaskState(task) for task in plan.tasks}

    async def supervise(self):
        s = self.run
        options = s.allowed()
        s.decision = await self.supervisor.decide(s.objective, options, [t.task.title for t in s.tasks.values()])
        s.current_task_id = s.decision.task_id

    async def analyze(self):
        s = self.run
        item = s.tasks[s.current_task_id]
        revision = None
        if item.stage == "revision_required":
            revision = {"prior_finding": item.finding.model_dump(), "feedback": item.reviews[-1].model_dump()}
            item.revisions += 1
        item.finding = await self.analyst.run(s.objective, item.task, [], self.context,
                                              s.dispatch, revision=revision)
        item.stage = "analyzed"

    async def verify(self):
        s = self.run
        item = s.tasks[s.current_task_id]
        review = await self.verifier.review(s.objective, item.task, item.finding)
        item.reviews.append(review)
        item.stage = review.verdict
        return "task_accepted" if item.stage == "accepted" else "revision_requested"

    async def report(self):
        s = self.run
        findings = s.accepted()
        limitations = list(dict.fromkeys(
            text for item in s.tasks.values() for text in item.reviews[-1].limitations))
        report = await self.reporter.consolidate(s.objective, findings, limitations)
        s.report = PublishedReport(**report.model_dump(), review_limitations=limitations)

    async def finalize(self):
        s = self.run
        findings = s.accepted()
        revisions = sum(item.revisions for item in s.tasks.values())
        if (s.report is None or {i for sec in s.report.sections for i in sec.related_task_ids} != set(s.tasks)
                or s.calls != required_calls(len(findings), 0) + 4 * revisions
                or s.steps != s.calls + 1 or len(s.trace) != s.steps - 1):
            raise InvalidState()
        s.status = "completed"
        return "workflow_completed"

    def node(self, name: str, agent: str, operation: Callable[[], Awaitable], action: Action | None = None):
        async def execute(state: Channel) -> Channel:
            s = state["run"]
            if s is not self.run or s.status != "running":
                raise InvalidState()
            if s.steps >= s.limits.supervisor_max_steps:
                raise BudgetExceeded()
            s.steps += 1
            s.current_agent = agent
            s.current_task_id = s.decision.task_id if action and s.decision else None
            started = perf_counter_ns()
            event, status = "agent_failed", "failed"
            try:
                if action and (not s.decision or s.decision.action != action
                               or (action, s.current_task_id) not in s.allowed()):
                    raise TransitionInvalid()
                event = await operation() or "agent_completed"
                status = "completed"
            finally:
                entry = TraceEvent(sequence_number=s.steps, agent_name=agent, task_id=s.current_task_id,
                                   event_type=event, status=status, timestamp=datetime.now(timezone.utc),
                                   model_calls=s.calls, duration_ms=(perf_counter_ns()-started)//1_000_000)
                s.trace.append(entry)
                logger.info("supervised.step", extra={"fields": {"execution_id": str(s.execution_id),
                            "node": name, **entry.model_dump(mode="json")}})
            return {"run": s}
        return execute

    def compile(self):
        graph = StateGraph(Channel)
        graph.add_node("plan", self.node("plan", "planner", self.plan))
        graph.add_node("supervise", self.node("supervise", "supervisor", self.supervise))
        routes = {"analyze_task": ("analyst", self.analyze), "revise_task": ("analyst", self.analyze),
                  "verify_task": ("verification", self.verify), "generate_report": ("report", self.report)}
        for action, (agent, operation) in routes.items():
            graph.add_node(action, self.node(action, agent, operation, action))
            graph.add_edge(action, "finalize" if action == "generate_report" else "supervise")
        graph.add_node("finalize", self.node("finalize", "finalizer", self.finalize))
        graph.add_edge(START, "plan")
        graph.add_edge("plan", "supervise")
        graph.add_conditional_edges("supervise", lambda state: state["run"].decision.action,
                                    {action: action for action in routes})
        graph.add_edge("finalize", END)
        return graph.compile()
