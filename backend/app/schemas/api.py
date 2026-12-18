from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: Annotated[str, StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=8000,
    )]


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    token: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=256)]


class RunResponse(BaseModel):
    execution_id: UUID
    status: Literal["completed"] = "completed"
    output: str
    model: str
    duration_ms: int = Field(ge=0)


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str


class SystemStatus(BaseModel):
    provider: str
    model: str
    provider_status: Literal["available", "unavailable", "timeout", "error"]
    model_status: Literal["installed", "missing", "unknown"]


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: UUID


class ErrorResponse(BaseModel):
    error: ErrorDetail
