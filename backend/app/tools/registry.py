import ast
import operator
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.core.errors import AppError
from app.schemas.workflow import StrictRecord, NonBlank


class ToolError(AppError):
    def __init__(self, code: str, status: int = 422):
        self.code = code
        self.status_code = status
        self.message = "The research operation could not be completed."


class Calculation(StrictRecord):
    expression: Annotated[NonBlank, Field(max_length=160)]


class Clock(StrictRecord):
    timezone: Annotated[NonBlank, Field(max_length=80)] = "UTC"
    format: Literal["iso", "date"] = "iso"


class Search(StrictRecord):
    query: Annotated[NonBlank, Field(max_length=240)]
    limit: int = Field(default=1, ge=1, le=3)


class Source(StrictRecord):
    title: Annotated[NonBlank, Field(max_length=240)]
    excerpt: Annotated[NonBlank, Field(max_length=1200)]
    url: Annotated[str, Field(max_length=2048)] | None = None


class ToolResult(StrictRecord):
    sources: list[Source] = Field(min_length=1, max_length=3)


class CalculationResult(ToolResult):
    value: int | float


class ClockResult(ToolResult):
    timestamp: str
    timezone: str


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow}


def arithmetic(node, depth=0):
    if depth > 12:
        raise ValueError
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        value = node.value
    elif isinstance(node, ast.UnaryOp) and type(node.op) in (ast.UAdd, ast.USub):
        child = arithmetic(node.operand, depth + 1)
        value = child if isinstance(node.op, ast.UAdd) else -child
    elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
        left = arithmetic(node.left, depth + 1)
        right = arithmetic(node.right, depth + 1)
        if isinstance(node.op, ast.Pow) and (abs(right) > 12 or int(right) != right):
            raise ValueError
        value = OPS[type(node.op)](left, right)
    else:
        raise ValueError
    if not abs(value) <= 10**15:
        raise ValueError
    return value


async def calculate(args: Calculation):
    try:
        # The expression becomes evidence, so comments and other free text must not parse.
        if args.expression.count("(") > 12 or not re.fullmatch(r"[0-9eE+\-*/%(). ]+", args.expression):
            raise ValueError
        tree = ast.parse(args.expression, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > 64:
            raise ValueError
        value = arithmetic(tree.body)
    except (ValueError, ArithmeticError, SyntaxError):
        raise ToolError("invalid_tool_arguments") from None
    return CalculationResult(value=value, sources=[Source(title="Calculator", excerpt=f"{args.expression} = {value}")])


async def clock(args: Clock):
    try:
        now = datetime.now(ZoneInfo(args.timezone))
    except (ValueError, OSError, ZoneInfoNotFoundError):
        raise ToolError("invalid_tool_arguments") from None
    value = now.date().isoformat() if args.format == "date" else now.isoformat()
    return ClockResult(timestamp=now.isoformat(), timezone=args.timezone, sources=[Source(title=args.timezone, excerpt=value)])


class ToolInfo(StrictRecord):
    name: str
    description: str
    input_schema: dict
    available: bool
    network: bool
    enabled: bool = True
    permission: Literal["read_only"] = "read_only"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_type: type[StrictRecord]
    execute: Callable[..., Awaitable[ToolResult]]
    network: bool = False
    available: bool = True
    enabled: bool = True
    timeout: float = 15
    output_type: type[ToolResult] = ToolResult


class ToolRegistry:
    def __init__(self, entries: list[Tool]):
        self.entries = {}
        for entry in entries:
            if entry.name in self.entries:
                raise ValueError("Duplicate tool")
            self.entries[entry.name] = entry

    def resolve(self, name):
        entry = self.entries.get(name)
        if entry is None:
            raise ToolError("unknown_tool")
        if not entry.available:
            raise ToolError("tool_unavailable", 503)
        return entry

    def only(self, names):
        """The same tools, with every tool outside names marked unavailable."""
        allowed = set(names)
        return ToolRegistry([entry if entry.name in allowed else replace(entry, available=False)
                             for entry in self.entries.values()])

    def switched_off(self, names):
        """The same tools, with every tool in names switched off by an administrator and so unavailable."""
        off = set(names)
        return ToolRegistry([replace(entry, enabled=False, available=False) if entry.name in off else entry
                             for entry in self.entries.values()])

    def describe(self):
        return [ToolInfo(name=t.name, description=t.description, input_schema=t.input_type.model_json_schema(),
                         available=t.available, network=t.network, enabled=t.enabled) for t in self.entries.values()]
