from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: Annotated[str, StringConstraints(
        strict=True, strip_whitespace=True, min_length=1, max_length=8000,
    )]


class SignIn(BaseModel):
    """Either the API token, or a username and password."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    token: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=256)] | None = None
    # An email address, or the plain username of an account made before 0.13.0.
    username: Annotated[str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=254)] | None = None
    password: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=256)] | None = None

    @model_validator(mode="after")
    def one_method(self):
        by_token = self.token is not None and self.username is None and self.password is None
        by_password = self.token is None and self.username is not None and self.password is not None
        if not (by_token or by_password):
            raise ValueError("Send a token, or a username and password")
        return self


class TokenUsage(BaseModel):
    """Measured tokens for one execution. Totals cover only calls whose counts the provider reported."""

    model_config = ConfigDict(strict=True, extra="forbid")
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    reported_calls: int = Field(ge=0)
    unreported_calls: int = Field(ge=0)


class RunResponse(BaseModel):
    execution_id: UUID
    status: Literal["completed"] = "completed"
    output: str
    model: str
    duration_ms: int = Field(ge=0)
    token_usage: TokenUsage


class Health(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    # Whether POST /api/v1/register accepts new accounts, so a sign-in page knows to offer it.
    registration: bool = False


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
