"""Authorization. The boundary finds who sent a request; each route states the least role it needs."""
from fastapi import Depends, Request

from app.core.errors import AuthError
from app.core.security import Principal
from app.schemas.accounts import RANK


def audit(request: Request, event: str, outcome: str, target: str | None = None,
          principal: Principal | None = None, actor: str | None = None, **detail) -> None:
    """Record a security event. Metadata only: never objectives, documents, passwords or tokens."""
    accounts = getattr(request.app.state, "accounts", None)
    if accounts is None:
        return
    who = principal or getattr(request.state, "principal", None)
    accounts.audit(event, outcome, actor or (who.actor if who else None), request.state.client,
                   request.state.request_id, target, **detail)


def allow(role: str):
    async def check(request: Request) -> Principal:
        principal = getattr(request.state, "principal", None)
        if principal is None or RANK[principal.role] < RANK[role]:
            route = getattr(request.scope.get("route"), "path", request.url.path)
            audit(request, "access", "denied", f"{request.method} {route}", required=role)
            raise AuthError("forbidden")
        return principal

    check.required_role = role
    return Depends(check)


VIEWER, OPERATOR, ADMIN = allow("viewer"), allow("operator"), allow("admin")
