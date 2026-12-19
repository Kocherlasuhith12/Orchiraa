from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.access import ADMIN, VIEWER, audit
from app.core.errors import AppError, AuthError, InvalidToken, StudioError, TooManyAttempts
from app.core.passwords import hash_async, verify_async
from app.core.security import COOKIE, TOKEN_PRINCIPAL, Principal
from app.schemas.accounts import AuditLog, Me, PasswordChange, User, UserCreate, UserList, UserUpdate
from app.schemas.api import ErrorResponse, SignIn
from app.schemas.studio import Registration
from app.storage.accounts import AccountStore

router = APIRouter()
ERRORS = {code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 415, 422)}


class AccountsUnavailable(AppError):
    status_code = 503
    code = "accounts_unavailable"
    message = "Accounts need the backend's database, which is not open."


async def get_accounts(request: Request) -> AccountStore:
    accounts = getattr(request.app.state, "accounts", None)
    if accounts is None:
        raise AccountsUnavailable()
    return accounts


Accounts = Annotated[AccountStore, Depends(get_accounts)]


def strong(username: str, password: str) -> None:
    # New and changed passwords only. Sign-in still accepts up to 256 characters, so no older account is locked out.
    if not 8 <= len(password) <= 100 or password.casefold() == username.casefold():
        raise AuthError("weak_password")


def cookie(response: Response, request: Request, value: str, seconds: int) -> None:
    response.set_cookie(COOKIE, value, max_age=seconds, path="/", httponly=True, samesite="strict",
                        secure=request.url.scheme == "https")


@router.post("/api/v1/session", status_code=204, responses={
    code: {"model": ErrorResponse} for code in (400, 401, 413, 415, 422, 429, 503)
})
async def sign_in(body: SignIn, request: Request, accounts: Accounts) -> Response:
    """Exchange the API token, or a username and password, for a session cookie that page scripts cannot read."""
    credentials = request.app.state.credentials
    guard = request.app.state.sign_in_guard
    client = request.state.client
    method = "token" if body.token is not None else "password"
    if wait := guard.wait(client):
        audit(request, "sign_in", "denied", method=method, reason="locked_out")
        raise TooManyAttempts(wait)
    if body.token is not None:
        if not credentials.token_ok(body.token):
            guard.failed(client)
            audit(request, "sign_in", "failure", method=method)
            raise InvalidToken()
        principal = TOKEN_PRINCIPAL
    else:
        found = accounts.login(body.username)
        ok = await verify_async(body.password, found[1] if found else None)
        if not ok or found[0].disabled:
            guard.failed(client)
            # Name the account only when it exists, so a password typed into the wrong field is not stored.
            audit(request, "sign_in", "failure", actor=found[0].username if found else None, method=method)
            raise AuthError("invalid_credentials")
        user = found[0]
        principal = Principal(kind="user", role=user.role, user_id=user.user_id, username=user.username)
    response = Response(status_code=204)
    cookie(response, request, accounts.open_session(principal, credentials.session_seconds),
           credentials.session_seconds)
    audit(request, "sign_in", "success", principal=principal, method=method)
    return response


@router.post("/api/v1/register", status_code=204, responses={
    code: {"model": ErrorResponse} for code in (403, 409, 413, 415, 422, 429, 503)
})
async def register(body: Registration, request: Request, accounts: Accounts) -> Response:
    """Create an account from an email address and sign it in, when self sign-up is on.

    The first account becomes an administrator. Later ones get the configured registration role.
    """
    if not request.app.state.settings.self_registration:
        raise StudioError("registration_disabled")
    guard = request.app.state.sign_in_guard
    client = request.state.client
    if wait := guard.wait(client):
        audit(request, "user.registered", "denied", reason="locked_out")
        raise TooManyAttempts(wait)
    # Every attempt counts against the client, so one address cannot create accounts in bulk.
    guard.failed(client)
    strong(body.username, body.password)
    password_hash = await hash_async(body.password)
    user = accounts.register_user(body.username, password_hash, request.app.state.settings.registration_role)
    principal = Principal(kind="user", role=user.role, user_id=user.user_id, username=user.username)
    audit(request, "user.registered", "success", str(user.user_id), principal=principal, role=user.role)
    response = Response(status_code=204)
    seconds = request.app.state.credentials.session_seconds
    cookie(response, request, accounts.open_session(principal, seconds), seconds)
    return response


@router.delete("/api/v1/session", status_code=204)
async def sign_out(request: Request) -> Response:
    """End this browser's session on the server, then clear its cookie."""
    accounts = getattr(request.app.state, "accounts", None)
    value = request.cookies.get(COOKIE)
    if accounts is not None and value:
        principal = accounts.session(value)
        accounts.close_session(value)
        if principal:
            audit(request, "sign_out", "success", principal=principal)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    return response


@router.post("/api/v1/session/revoke", status_code=204, dependencies=[VIEWER], responses=ERRORS)
async def sign_out_everywhere(request: Request, accounts: Accounts) -> Response:
    """End every session of the signed-in account, including this one. Send {} as JSON."""
    principal = request.state.principal
    count = accounts.close_all(principal)
    audit(request, "sessions.revoked", "success", principal.actor, count=count)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
    return response


@router.get("/api/v1/me", dependencies=[VIEWER], responses=ERRORS)
async def me(request: Request) -> Me:
    p = request.state.principal
    return Me(kind=p.kind, user_id=p.user_id, username=p.username, role=p.role)


@router.post("/api/v1/me/password", status_code=204, dependencies=[VIEWER], responses=ERRORS)
async def change_password(body: PasswordChange, request: Request, accounts: Accounts) -> Response:
    """Change your own password. Ends all your sessions, then signs this browser in again."""
    principal = request.state.principal
    if principal.user_id is None:
        raise AuthError("forbidden")
    if not await verify_async(body.current_password, accounts.password_hash(principal.user_id)):
        audit(request, "password.changed", "failure", principal.actor)
        raise AuthError("invalid_credentials")
    strong(principal.username, body.new_password)
    accounts.update_user(principal.user_id, None, None, await hash_async(body.new_password))
    audit(request, "password.changed", "success", principal.actor)
    response = Response(status_code=204)
    seconds = request.app.state.credentials.session_seconds
    cookie(response, request, accounts.open_session(principal, seconds), seconds)
    return response


@router.get("/api/v1/users", dependencies=[ADMIN], responses=ERRORS)
async def list_users(accounts: Accounts) -> UserList:
    return UserList(users=accounts.users())


@router.post("/api/v1/users", status_code=201, dependencies=[ADMIN], responses=ERRORS)
async def create_user(body: UserCreate, request: Request, accounts: Accounts) -> User:
    strong(body.username, body.password)
    user = accounts.create_user(body.username, await hash_async(body.password), body.role)
    audit(request, "user.created", "success", str(user.user_id), role=user.role)
    return user


@router.patch("/api/v1/users/{user_id}", dependencies=[ADMIN], responses=ERRORS)
async def update_user(user_id: UUID, body: UserUpdate, request: Request, accounts: Accounts) -> User:
    """Change a role, disable or enable, or set a new password. Ends that account's sessions."""
    current = accounts.user(user_id)
    if body.password is not None:
        strong(current.username, body.password)
    password_hash = await hash_async(body.password) if body.password is not None else None
    user = accounts.update_user(user_id, body.role, body.disabled, password_hash)
    changed = [name for name in ("role", "disabled", "password") if getattr(body, name) is not None]
    audit(request, "user.updated", "success", str(user_id), changed=changed, role=user.role, disabled=user.disabled)
    return user


@router.delete("/api/v1/users/{user_id}", status_code=204, dependencies=[ADMIN], responses=ERRORS)
async def delete_user(user_id: UUID, request: Request, accounts: Accounts) -> Response:
    accounts.delete_user(user_id)
    audit(request, "user.deleted", "success", str(user_id))
    return Response(status_code=204)


@router.get("/api/v1/audit", dependencies=[ADMIN], responses=ERRORS)
async def audit_log(accounts: Accounts, limit: Annotated[int, Query(ge=1, le=500)] = 100,
                    before: Annotated[int | None, Query(ge=1)] = None) -> AuditLog:
    """Security events, newest first. Page back with before set to the last id."""
    return AuditLog(events=accounts.audit_events(limit, before))
