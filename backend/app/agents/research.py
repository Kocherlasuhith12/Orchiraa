from app.agents.supervised import StructuredAgent
from app.core.errors import AppError
from app.schemas.research import ToolSelection
from app.schemas.supervised import VerificationOutput


class ResearchInvalid(AppError):
    code = "research_output_invalid"
    status_code = 502
    message = "The model returned invalid research output."


class ResearchAgent(StructuredAgent):
    async def select(self, task, catalog, maximum, guidance=""):
        schema = ToolSelection.model_json_schema()
        schema["properties"]["task_id"]["const"] = task.task_id
        choices = []
        for tool in catalog:
            if tool.available:
                choices.append({"type": "object", "properties": {
                    "tool_name": {"const": tool.name}, "arguments": tool.input_schema},
                    "required": ["tool_name", "arguments"], "additionalProperties": False})
        schema["properties"]["calls"].update(items={"anyOf": choices}, maxItems=maximum)
        result = await self.ask(ToolSelection, "Choose the fewest relevant read-only calls to obtain evidence." + guidance,
                                {"task": task.model_dump(), "available_tools": [
                                    (t.name, t.description) for t in catalog if t.available]}, ResearchInvalid, schema)
        if result.task_id != task.task_id or len(result.calls) > maximum:
            raise ResearchInvalid()
        return result

    async def record(self, record, instruction, data, task_id=None, ids=None, acceptable=True):
        schema = record.model_json_schema()
        if task_id is not None:
            schema["properties"]["task_id"]["const"] = task_id
        if record is VerificationOutput:
            # Express the verdict-dependent requirements in the provider schema too.
            common = schema["properties"]
            # A task has one completion criterion; bounding the lists stops invented entries and saves tokens.
            common["criteria_results"]["maxItems"] = 1
            common["limitations"]["maxItems"] = 2
            accepted = {**common, "verdict": {"const": "accepted"}, "issues": {"const": []},
                        "revision_instruction": {"type": "null"},
                        "criteria_results": {**common["criteria_results"], "items": {
                            "type": "object", "required": ["assessment", "met"], "additionalProperties": False,
                            "properties": {"assessment": {"type": "string", "minLength": 1, "maxLength": 320},
                                           "met": {"const": True}}}}}
            revise = {**common, "verdict": {"const": "revision_required"},
                      "issues": {**common["issues"], "minItems": 1},
                      "revision_instruction": {"type": "string", "minLength": 1, "maxLength": 320}}
            # A finding that reports its criterion unmet cannot be accepted, so the model may only ask for a revision.
            branches = (accepted, revise) if acceptable else (revise,)
            schema["anyOf"] = [{"type": "object", "properties": props, "required": schema["required"],
                                "additionalProperties": False} for props in branches]
            # Use the alternatives as the root grammar for constrained decoders.
            for key in ("type", "properties", "required", "additionalProperties"):
                schema.pop(key, None)
        if ids is not None:
            props = schema.get("$defs", {}).get("Section", schema)["properties"]
            props["evidence_ids"]["items"]["enum"] = list(ids)
        result = await self.ask(record, instruction, data, ResearchInvalid, schema)
        if task_id is not None and result.task_id != task_id:
            raise ResearchInvalid()
        return result
