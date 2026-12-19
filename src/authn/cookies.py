"""Portal httpOnly session cookie and double-submit X-CSRF-Token helpers."""

from __future__ import annotations

import hmac
import secrets

from fastapi import Request, Response

from core.errors import ForbiddenError

PORTAL_SESSION_COOKIE = "portal_session"
CSRF_COOKIE = "csrf_token"
CSRF_HEADER = "X-CSRF-Token"
DEFAULT_PORTAL_COOKIE_MAX_AGE = 24 * 3600


def set_portal_cookies(
    response: Response,
    *,
    session_token: str,
    csrf_token: str | None = None,
    secure: bool = False,
    max_age: int = DEFAULT_PORTAL_COOKIE_MAX_AGE,
) -> str:
    """Set httpOnly portal_session and readable double-submit csrf_token cookies."""
    resolved_csrf = csrf_token if csrf_token is not None else secrets.token_urlsafe(32)
    response.set_cookie(
        key=PORTAL_SESSION_COOKIE,
        value=session_token,
        httponly=True,
        samesite="lax",
        path="/",
        secure=secure,
        max_age=max_age,
    )
    response.set_cookie(
        key=CSRF_COOKIE,
        value=resolved_csrf,
        httponly=False,
        samesite="lax",
        path="/",
        secure=secure,
        max_age=max_age,
    )
    return resolved_csrf


def clear_portal_cookies(response: Response, *, secure: bool = False) -> None:
    """Expire both portal_session and csrf_token cookies."""
    response.delete_cookie(
        key=PORTAL_SESSION_COOKIE,
        path="/",
        samesite="lax",
        secure=secure,
        httponly=True,
    )
    response.delete_cookie(
        key=CSRF_COOKIE,
        path="/",
        samesite="lax",
        secure=secure,
        httponly=False,
    )


def verify_csrf_double_submit(request: Request) -> None:
    """Enforce constant-time double-submit CSRF cookie vs X-CSRF-Token header check."""
    cookie_token = request.cookies.get(CSRF_COOKIE)
    header_token = request.headers.get(CSRF_HEADER)
    if (
        not isinstance(cookie_token, str)
        or not cookie_token
        or not isinstance(header_token, str)
        or not header_token
        or not hmac.compare_digest(cookie_token, header_token)
    ):
        raise ForbiddenError("Missing or mismatched X-CSRF-Token header.")
