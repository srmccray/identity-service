"""Domain exception hierarchy and RFC 7807 Problem Details handlers."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.logging_middleware import get_request_id, resolve_request_id

PROBLEM_MEDIA_TYPE = "application/problem+json"


class AppError(Exception):
    """Base domain/application exception rendered as RFC 7807 Problem Details."""

    status_code: int = 500
    error_type: str = "urn:identity-service:error:internal"
    title: str = "Internal Server Error"

    def __init__(
        self,
        detail: str = "An unexpected error occurred.",
        *,
        status_code: int | None = None,
        error_type: str | None = None,
        title: str | None = None,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        if error_type is not None:
            self.error_type = error_type
        if title is not None:
            self.title = title


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    status_code = 404
    error_type = "urn:identity-service:error:not-found"
    title = "Resource Not Found"


class ConflictError(AppError):
    """Raised when an operation conflicts with current resource state."""

    status_code = 409
    error_type = "urn:identity-service:error:conflict"
    title = "Conflict"


class UnauthorizedError(AppError):
    """Raised when authentication credentials are missing or invalid."""

    status_code = 401
    error_type = "urn:identity-service:error:unauthorized"
    title = "Unauthorized"


class ForbiddenError(AppError):
    """Raised when an authenticated principal lacks required permissions."""

    status_code = 403
    error_type = "urn:identity-service:error:forbidden"
    title = "Forbidden"


class ValidationDomainError(AppError):
    """Raised when domain-level invariants or input rules fail."""

    status_code = 422
    error_type = "urn:identity-service:error:validation"
    title = "Validation Error"


class BadRequestError(AppError):
    """Raised when an HTTP, token, or OAuth2/OIDC request fails validation with HTTP 400."""

    status_code = 400
    error_type = "urn:identity-service:error:bad-request"
    title = "Bad Request"


def _extract_request_id(request: Request) -> str:
    state_id = getattr(request.state, "request_id", "")
    if isinstance(state_id, str) and state_id:
        return state_id
    ctx_id = get_request_id()
    if ctx_id:
        return ctx_id
    return resolve_request_id(request.headers.get("x-request-id"))


def _redact_secrets(message: str, request: Request) -> str:
    settings = getattr(request.app.state, "settings", None)
    if settings is None:
        return message
    sanitized = message
    for attr in ("admin_api_key", "google_client_secret", "ed25519_signing_keys_json"):
        secret = getattr(settings, attr, "")
        if isinstance(secret, str) and secret and secret in sanitized:
            sanitized = sanitized.replace(secret, "[REDACTED]")
    return sanitized


def build_problem_response(
    request: Request,
    *,
    status_code: int,
    error_type: str,
    title: str,
    detail: str,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    """Build an RFC 7807 application/problem+json response with correlation ID."""
    request_id = _extract_request_id(request)
    safe_detail = _redact_secrets(detail, request)
    body: dict[str, Any] = {
        "type": error_type,
        "title": title,
        "status": status_code,
        "detail": safe_detail,
        "instance": str(request.url.path),
        "request_id": request_id,
    }
    if extra:
        body.update(extra)
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type=PROBLEM_MEDIA_TYPE,
        headers={"X-Request-ID": request_id},
    )


def _format_validation_errors(exc: RequestValidationError) -> tuple[str, list[dict[str, Any]]]:
    items: list[dict[str, Any]] = []
    parts: list[str] = []
    for err in exc.errors():
        loc = [str(part) for part in err.get("loc", ())]
        msg = str(err.get("msg", "Invalid value"))
        err_type = str(err.get("type", "validation_error"))
        items.append({"loc": loc, "msg": msg, "type": err_type})
        loc_text = ".".join(loc) if loc else "request"
        parts.append(f"{loc_text}: {msg}")
    summary = "; ".join(parts) if parts else "Request validation failed."
    return summary, items


def register_exception_handlers(application: FastAPI) -> None:
    """Attach RFC 7807 Problem Details handlers to a FastAPI application."""

    @application.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return build_problem_response(
            request,
            status_code=exc.status_code,
            error_type=exc.error_type,
            title=exc.title,
            detail=exc.detail,
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        detail, errors = _format_validation_errors(exc)
        return build_problem_response(
            request,
            status_code=422,
            error_type="urn:identity-service:error:request-validation",
            title="Request Validation Failed",
            detail=detail,
            extra={"errors": errors},
        )

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        detail = str(exc.detail) if exc.detail else "HTTP error"
        return build_problem_response(
            request,
            status_code=exc.status_code,
            error_type=f"urn:identity-service:error:http-{exc.status_code}",
            title=detail if exc.status_code < 500 else "Internal Server Error",
            detail=detail,
        )

    @application.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, _exc: Exception) -> JSONResponse:
        return build_problem_response(
            request,
            status_code=500,
            error_type="urn:identity-service:error:internal",
            title="Internal Server Error",
            detail="An internal server error occurred.",
        )
