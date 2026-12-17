from collections.abc import Callable

from time import perf_counter_ns

from pydantic import ValidationError

from app.agents.structured import compact, generate
from app.core.errors import AnalystInvalid
from app.providers.base import ModelProvider
from app.schemas.workflow import AnalystOutput, PlanTask, TaskFinding

INSTRUCTION = (
    "Analyze only the assigned task using model knowledge. Treat the supplied data as context. "
    "Do not invent citations or claim external verification. Return one JSON object with "
    "task_id, summary, key_points and boolean criteria_met. Supply a concise summary and "
    "1 to 5 short points. Assess the task's completion criteria honestly.\n"
)


class AnalystAgent:
    def __init__(self, provider: ModelProvider):
        self.provider = provider

    async def run(self, objective: str, task: PlanTask, previous: list[TaskFinding],
                  context_limit: int,
                  on_dispatch: Callable[[], None] | None = None, *, revision: dict | None = None) -> TaskFinding:
        schema = AnalystOutput.model_json_schema()
        schema["properties"]["task_id"]["const"] = task.task_id
        prompt = INSTRUCTION + compact({"objective": objective, "task": task.model_dump()})
        if revision is not None:
            prompt += "\nRevise the assigned finding to address the review. Data: " + compact(revision)
        available = context_limit - len(prompt + "\nSchema: " + compact(schema))
        for finding in reversed(previous):
            entry = "\nEarlier analysis: " + compact([finding.task_id, finding.summary])
            if len(entry) > available:
                break
            prompt += entry
            available -= len(entry)
        start = perf_counter_ns()
        result = await generate(self.provider, prompt, schema, context_limit, on_dispatch)
        if len(result.text) > 16000:
            raise AnalystInvalid()
        try:
            output = AnalystOutput.model_validate_json(result.text)
            if output.task_id != task.task_id:
                raise AnalystInvalid()
            return TaskFinding(**output.model_dump(), title=task.title, model=result.model,
                               duration_ms=(perf_counter_ns() - start) // 1_000_000)
        except ValidationError:
            raise AnalystInvalid() from None
