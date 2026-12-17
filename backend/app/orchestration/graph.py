import logging
from time import perf_counter_ns
from typing import Literal

from langgraph.graph import END, START, StateGraph

from app.agents.analyst import AnalystAgent
from app.agents.planner import PlannerAgent
from app.core.errors import BudgetExceeded, Incomplete, InvalidState
from app.orchestration.state import WorkflowState
from app.providers.base import ModelProvider

logger = logging.getLogger("orchiraa.workflow")


def verify_progress(state: WorkflowState) -> None:
    plan = state["plan"]
    index = state["current_task_index"]
    results = state["task_results"]
    if (plan is None or plan.objective != state["objective"]
            or not 1 <= len(plan.tasks) <= state["max_tasks"]
            or not 0 <= index <= len(plan.tasks) or index != len(results)):
        raise InvalidState()
    for position, task in enumerate(plan.tasks, start=1):
        if task.task_id != position:
            raise InvalidState()
        if position <= index:
            finding = results[position - 1]
            if (finding.task_id, finding.title) != (position, task.title):
                raise InvalidState()
            if not finding.criteria_met:
                raise Incomplete()
    if state["model_calls"] != index + 1 or state["step_count"] != index + 1:
        raise InvalidState()
    remaining = len(plan.tasks) - index
    if (state["model_calls"] + remaining > state["max_model_calls"]
            or state["step_count"] + remaining + 1 > state["max_steps"]):
        raise BudgetExceeded()


class WorkflowGraph:
    """One instance per execution. Attempt counters survive node exceptions for logging."""

    def __init__(self, provider: ModelProvider, context_limit: int):
        self.planner = PlannerAgent(provider)
        self.analyst = AnalystAgent(provider)
        self.context_limit = context_limit
        self.steps = 0
        self.calls = 0
        self.node = ""
        self.task_id: int | None = None

    def event(self, name: str, state: WorkflowState, **fields) -> None:
        logger.info(name, extra={"fields": {
            "execution_id": str(state["execution_id"]), "node_name": self.node,
            "task_id": self.task_id, "step_count": self.steps, "model_calls": self.calls, **fields,
        }})

    def enter(self, state: WorkflowState, node: str, task_id: int | None = None) -> int:
        if state["status"] != "running" or (self.steps, self.calls) != (state["step_count"], state["model_calls"]):
            raise InvalidState()
        if self.steps >= state["max_steps"]:
            raise BudgetExceeded()
        self.node, self.task_id = node, task_id
        self.steps += 1
        self.event("workflow.node_started", state, status="running")
        return perf_counter_ns()

    def dispatch(self, state: WorkflowState) -> None:
        if self.calls >= state["max_model_calls"]:
            raise BudgetExceeded()
        self.calls += 1

    def finish(self, state: WorkflowState, started: int, **updates) -> dict:
        self.event("workflow.node_finished", state, status="completed",
                   duration_ms=(perf_counter_ns() - started) // 1_000_000)
        return {"model_calls": self.calls, "step_count": self.steps, **updates}

    async def plan_node(self, state: WorkflowState) -> dict:
        started = self.enter(state, "plan_node")
        plan = await self.planner.run(state["objective"], state["max_tasks"], self.context_limit,
                                      lambda: self.dispatch(state))
        return self.finish(state, started, plan=plan)

    async def analyze_task_node(self, state: WorkflowState) -> dict:
        verify_progress(state)
        index = state["current_task_index"]
        plan = state["plan"]
        if plan is None or index >= len(plan.tasks):
            raise InvalidState()
        task = plan.tasks[index]
        started = self.enter(state, "analyze_task_node", task.task_id)
        finding = await self.analyst.run(state["objective"], task, state["task_results"],
                                         self.context_limit, lambda: self.dispatch(state))
        if not finding.criteria_met:
            raise Incomplete()
        return self.finish(state, started, current_task_index=index + 1,
                           task_results=[*state["task_results"], finding])

    async def finalize_node(self, state: WorkflowState) -> dict:
        verify_progress(state)
        if state["plan"] is None or state["current_task_index"] != len(state["plan"].tasks):
            raise InvalidState()
        started = self.enter(state, "finalize_node")
        return self.finish(state, started, status="completed")

    @staticmethod
    def next_node(state: WorkflowState) -> Literal["analyze_task_node", "finalize_node"]:
        if state["plan"] is None:
            raise InvalidState()
        if state["current_task_index"] < len(state["plan"].tasks):
            return "analyze_task_node"
        return "finalize_node"

    def compile(self):
        graph = StateGraph(WorkflowState)
        graph.add_node("plan_node", self.plan_node)
        graph.add_node("analyze_task_node", self.analyze_task_node)
        graph.add_node("finalize_node", self.finalize_node)
        graph.add_edge(START, "plan_node")
        graph.add_edge("plan_node", "analyze_task_node")
        graph.add_conditional_edges("analyze_task_node", self.next_node)
        graph.add_edge("finalize_node", END)
        return graph.compile()
