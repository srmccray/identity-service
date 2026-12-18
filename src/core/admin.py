"""Admin API key verification dependency for operator-only HTTP endpoints."""

from __future__ import annotations

import hmac

from fastapi import Header, Request

from core.errors import ForbiddenError, UnauthorizedError


async def require_admin_api_key(
    request: Request,
    x_admin_key: str | None = Header(default=None, alias="X-Admin-Key"),
) -> None:
    """Verify the X-Admin-Key header in constant time against configured settings."""
    if not x_admin_key:
        raise UnauthorizedError("Missing X-Admin-Key header.")

    settings = getattr(request.app.state, "settings", None)
    expected_key = getattr(settings, "admin_api_key", "") if settings is not None else ""
    if not isinstance(expected_key, str) or not expected_key:
        raise ForbiddenError("Admin API access is not configured.")

    if not hmac.compare_digest(x_admin_key, expected_key):
        raise ForbiddenError("Invalid X-Admin-Key credential.")
