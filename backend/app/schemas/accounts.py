from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.schemas.workflow import StrictRecord

Role = Literal["viewer", "operator", "admin"]
# Each role can do everything the roles before it can.
RANK: dict[str, int] = {"viewer": 0, "operator": 1, "admin": 2}
# New accounts sign in with an email address. It is stored in lower case in the username field.
EMAIL_PATTERN = (r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
                 r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
Email = Annotated[str, StringConstraints(strict=True, strip_whitespace=True, to_lower=True, max_length=254,
                                         pattern=EMAIL_PATTERN)]
Password = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=256)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class UserCreate(Request):
    username: Email
    password: Password
    role: Role


class UserUpdate(Request):
    role: Role | None = None
    disabled: bool | None = None
    password: Password | None = None

    @model_validator(mode="after")
    def something(self):
        if self.role is None and self.disabled is None and self.password is None:
            raise ValueError("Change at least one field")
        return self


class PasswordChange(Request):
    current_password: Password
    new_password: Password


class User(StrictRecord):
    user_id: UUID
    username: str
    role: Role
    disabled: bool
    created_at: datetime


class UserList(StrictRecord):
    users: list[User]


class Me(StrictRecord):
    """Who the request is from. The API token acts as an administrator with no account."""

    kind: Literal["token", "user"]
    user_id: UUID | None
    username: str | None
    role: Role


class AuditEvent(StrictRecord):
    id: int
    at: datetime
    event: str
    outcome: Literal["success", "failure", "denied"]
    actor: str | None
    client: str | None
    request_id: UUID | None
    target: str | None
    detail: dict[str, Any] | None


class AuditLog(StrictRecord):
    events: list[AuditEvent]
