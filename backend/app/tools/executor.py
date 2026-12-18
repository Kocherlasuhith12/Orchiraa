import asyncio
import hashlib
import logging
from collections import Counter
from datetime import datetime, timezone
from time import monotonic
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError

from app.core.errors import AppError
from app.core.telemetry import TRACER, Status, StatusCode
from app.schemas.research import Evidence, ToolCall, ToolEvent
from app.tools.registry import ToolError, ToolResult


logger = logging.getLogger("orchiraa.research")


def event(name, execution_id, **fields):
    logger.info(name, extra={"fields": {"execution_id": str(execution_id), **fields}})


class ToolExecutor:
    def __init__(self, registry, settings, execution_id, deadline):
        self.registry = registry
        self.settings = settings
        self.execution_id = execution_id
        self.deadline = deadline
        self.counts: Counter[int] = Counter()
        self.trace: list[ToolEvent] = []
        self.evidence: dict[str, Evidence] = {}
        self.requests: dict[UUID, ToolCall] = {}
        self.results: dict[UUID, ToolResult] = {}

    async def run(self, call, task_id):
        entry = self.registry.resolve(call.tool_name)
        try:
            args = entry.input_type.model_validate(call.arguments)
        except ValidationError:
            raise ToolError("invalid_tool_arguments") from None
        if (sum(self.counts.values()) >= self.settings.research_max_tool_calls
                or self.counts[task_id] >= self.settings.research_max_tool_calls_per_task):
            raise ToolError("tool_budget_exhausted")
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            raise ToolError("research_timeout", 504)
        self.counts[task_id] += 1
        call_id = uuid4()
        self.requests[call_id] = call
        meta = dict(tool_name=entry.name, task_id=task_id, tool_call_id=str(call_id))
        start = monotonic()
        event("tool.started", self.execution_id, **meta, status="running")
        count = 0
        status = "failed"
        code = "tool_execution_failed"
        # Names and counts only: arguments and results can hold retrieved text.
        current = TRACER.start_span(f"tool {entry.name}", attributes={
            "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": entry.name,
            "orchiraa.task_id": task_id, "orchiraa.tool_call_id": str(call_id)})
        try:
            async with asyncio.timeout(min(remaining, entry.timeout, self.settings.research_tool_timeout_seconds)):
                result = entry.output_type.model_validate((await entry.execute(args)).model_dump())
            if len(result.model_dump_json().encode()) > 16384:
                raise ToolError("tool_response_too_large", 502)
            if len(self.evidence) + len(result.sources) > self.settings.research_max_evidence_records:
                raise ToolError("evidence_capacity_exhausted")
            records = [Evidence(evidence_id=uuid4().hex, execution_id=self.execution_id, task_id=task_id,
                                tool_call_id=call_id, source_type=entry.name, source_title=s.title,
                                source_url=s.url, excerpt=s.excerpt, retrieved_at=datetime.now(timezone.utc),
                                content_hash=hashlib.sha256(s.excerpt.encode("utf-8")).hexdigest())
                       for s in result.sources]
            self.results[call_id] = result
            self.evidence.update((r.evidence_id, r) for r in records)
            count = len(records)
            event("evidence.collected", self.execution_id, **meta, evidence_count=count)
            status = "completed"
            return records
        except (TimeoutError, httpx.TimeoutException):
            code = "research_timeout" if monotonic() >= self.deadline else "tool_timeout"
            raise ToolError(code, 504) from None
        except asyncio.CancelledError:
            code = "cancelled"
            raise
        except AppError as exc:
            code = exc.code
            raise
        except (OSError, httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            raise ToolError(code, 502) from None
        finally:
            ms = int((monotonic() - start) * 1000)
            self.trace.append(ToolEvent(tool_name=entry.name, tool_call_id=call_id, task_id=task_id,
                                        duration_ms=ms, evidence_count=count, status=status))
            event("tool." + status, self.execution_id, **meta, duration_ms=ms, evidence_count=count,
                  status=status, **({"error_code": code} if status == "failed" else {}))
            current.set_attribute("orchiraa.evidence_count", count)
            if status == "failed":
                current.set_attribute("error.type", code)
                current.set_status(Status(StatusCode.ERROR))
            current.end()

    def resolve(self, ids, task_id=None):
        if len(set(ids)) != len(ids):
            raise ToolError("invalid_evidence_reference", 502)
        records = [self.evidence.get(i) for i in ids]
        if any(r is None or r.execution_id != self.execution_id
               or (task_id is not None and task_id != r.task_id) for r in records):
            raise ToolError("invalid_evidence_reference", 502)
        return records
