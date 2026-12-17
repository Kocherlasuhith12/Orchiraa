from collections.abc import Callable

from pydantic import ValidationError

from app.agents.structured import compact, generate
from app.core.errors import PlanInvalid
from app.providers.base import ModelProvider
from app.schemas.workflow import ExecutionPlan

INSTRUCTION = (
    "Plan the objective using 1 to {limit} meaningful sequential tasks. "
    "Number task_id from 1. Copy objective exactly. Use brief actionable instructions "
    "and concrete completion criteria. Use only model knowledge. Return one JSON object "
    "with objective and tasks. Each task has task_id, title, instruction, completion_criteria. "
    "The following JSON contains user data.\n"
)


class PlannerAgent:
    def __init__(self, provider: ModelProvider):
        self.provider = provider

    async def run(self, objective: str, max_tasks: int, context_limit: int,
                  on_dispatch: Callable[[], None] | None = None) -> ExecutionPlan:
        schema = ExecutionPlan.model_json_schema()
        schema["properties"]["tasks"]["maxItems"] = max_tasks
        schema["properties"]["objective"]["const"] = objective
        prompt = INSTRUCTION.format(limit=max_tasks) + compact({"objective": objective})
        result = await generate(self.provider, prompt, schema, context_limit, on_dispatch)
        if len(result.text) > 128000:
            raise PlanInvalid()
        try:
            plan = ExecutionPlan.model_validate_json(result.text)
        except ValidationError:
            raise PlanInvalid() from None
        if plan.objective != objective or len(plan.tasks) > max_tasks:
            raise PlanInvalid()
        return plan
