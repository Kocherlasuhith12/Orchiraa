import asyncio
import logging
from http import HTTPStatus
from time import perf_counter_ns
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import cookie_parser
from starlette.exceptions import HTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import AppError
from app.core.telemetry import trace
from app.core.security import COOKIE, OPEN_PATHS
from app.schemas.api import ErrorDetail, ErrorResponse
from app.services.knowledge import UPLOAD_TYPES

logger = logging.getLogger("orchiraa.http")


def error_response(status: int, code: str, message: str, request_id: UUID) -> JSONResponse:
    envelope = ErrorResponse(error=ErrorDetail(code=code, message=message, request_id=request_id))
    return JSONResponse(envelope.model_dump(mode="json"), status_code=status)


class ApiCors(CORSMiddleware):
    def preflight_response(self, request_headers: Headers) -> Response:
        response = super().preflight_response(request_headers)
        if response.status_code < 400:
            return response
        request_id = uuid4()
        error = error_response(400, "cors_denied", "Browser preflight was denied.", request_id)
        for name, value in response.headers.items():
            if name.startswith("access-control-") or name == "vary":
                error.headers[name] = value
        error.headers["X-Request-ID"] = str(request_id)
        return error


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError) -> JSONResponse:
        response = error_response(exc.status_code, exc.code, exc.message, request.state.request_id)
        if retry_after := getattr(exc, "retry_after", None):
            response.headers["Retry-After"] = str(retry_after)
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        message = "Supply a JSON object with one objective of 1 to 8000 characters."
        if request.url.path == "/api/v1/session":
            message = "Supply a JSON object with one token."
        if request.url.path in {"/api/v1/workflows/run", "/api/v1/workflows/supervised/run", "/api/v1/workflows/research/run",
                                "/api/v1/workflows/research/stream", "/api/v1/runs"} and request.method == "POST":
            message = "Supply an objective of 1 to 8000 characters and optionally a positive integer max_tasks."
        elif request.url.path.startswith("/api/v1/runs"):
            message = "Supply a valid run ID and query values within their limits."
        elif request.url.path.startswith("/api/v1/documents"):
            message = "Supply a title of 1 to 200 characters, a valid document ID and query values within their limits."
        return error_response(422, "invalid_request", message, request.state.request_id)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        try:
            message = HTTPStatus(exc.status_code).phrase
        except ValueError:
            message = "HTTP request failed."
        response = error_response(exc.status_code, "http_error", message, request.state.request_id)
        response.headers.update(exc.headers or {})
        return response


class RequestBoundary:
    """Bound body reads before FastAPI parses JSON, including chunked transfers."""

    def __init__(self, app: ASGIApp, settings: Settings):
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request_id = uuid4()
        # FastAPI opens the server span itself. Adding the request ID correlates traces with logs and error bodies.
        trace.get_current_span().set_attribute("orchiraa.request_id", str(request_id))
        scope.setdefault("state", {})["request_id"] = request_id
        started = perf_counter_ns()
        status = 499
        response_started = False

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                MutableHeaders(scope=message)["X-Request-ID"] = str(request_id)
            await send(message)

        async def reject(status_code: int, code: str, detail: str, **extra: str) -> None:
            response = error_response(status_code, code, detail, request_id)
            response.headers.update(extra)
            await response(scope, receive, send_with_id)

        try:
            headers = Headers(scope=scope)
            # Checking the Host header stops a hostile page from reaching the API through DNS rebinding.
            try:
                host = urlsplit("//" + headers.get("host", "")).hostname
            except ValueError:
                host = None
            if host not in self.settings.allowed_hosts:
                await reject(400, "host_denied", "This host name is not allowed.")
                return
            state = scope["app"].state
            client = scope["client"][0] if scope.get("client") else "unknown"
            scope["state"]["client"] = client
            if wait := state.rate_limit.check(client):
                await reject(429, "rate_limited", "Too many requests. Wait before trying again.",
                             **{"Retry-After": str(wait)})
                return
            if scope["path"] not in OPEN_PATHS:
                bearer = headers.get("authorization")
                if bearer and (wait := state.sign_in_guard.wait(client)):
                    # A locked-out client cannot test tokens at all, not even a correct one.
                    await reject(429, "too_many_attempts", "Too many wrong tokens. Wait before trying again.",
                                 **{"Retry-After": str(wait)})
                    return
                # A Bearer header decides on its own, so a session cookie cannot cover for wrong guesses.
                if bearer:
                    allowed = state.credentials.bearer_ok(bearer)
                    if not allowed:
                        state.sign_in_guard.failed(client)
                else:
                    allowed = state.credentials.session_ok(cookie_parser(headers.get("cookie", "")).get(COOKIE))
                if not allowed:
                    await reject(401, "authentication_required", "Sign in or send the API token.",
                                 **{"WWW-Authenticate": "Bearer"})
                    return
            # Document uploads are raw files with their own size limit. Every other body is JSON.
            upload = scope["method"] == "POST" and scope["path"] == "/api/v1/documents"
            limit = self.settings.knowledge_max_upload_bytes if upload else self.settings.max_body_bytes
            length = headers.get("content-length")
            if length is not None:
                if not length.isascii() or not length.isdecimal() or len(length) > 20:
                    await reject(400, "invalid_length", "Invalid Content-Length header.")
                    return
                if int(length) > limit:
                    await reject(413, "body_too_large", "Request body exceeds the byte limit.")
                    return
            media_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if upload and media_type not in UPLOAD_TYPES:
                await reject(415, "unsupported_media_type", "Use text/plain, text/markdown or application/pdf.")
                return
            if scope["method"] == "POST" and not upload and media_type != "application/json":
                await reject(415, "unsupported_media_type", "Use application/json.")
                return

            body = bytearray()
            try:
                async with asyncio.timeout(self.settings.upload_timeout_seconds):
                    while True:
                        chunk = await receive()
                        if chunk["type"] == "http.disconnect":
                            return
                        data = chunk.get("body", b"")
                        if len(body) + len(data) > limit:
                            await reject(413, "body_too_large", "Request body exceeds the byte limit.")
                            return
                        body.extend(data)
                        if not chunk.get("more_body"):
                            break
            except TimeoutError:
                await reject(408, "upload_timeout", "Request body did not arrive in time.")
                return

            replayed = False

            async def replay() -> Message:
                nonlocal replayed
                if replayed:
                    return await receive()
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}

            await self.app(scope, replay, send_with_id)
        except Exception as exc:
            if response_started:
                raise
            logger.error("request.failed", extra={"fields": {
                "request_id": str(request_id), "exception_type": type(exc).__name__,
            }})
            await reject(500, "internal_error", "The request could not be completed.")
        finally:
            route = scope.get("route")
            logger.info("request.finished", extra={"fields": {
                "request_id": str(request_id), "method": scope["method"],
                "route": getattr(route, "path", None), "status": status,
                "duration_ms": (perf_counter_ns() - started) // 1_000_000,
            }})
