"""Runtime authentication mode and email allowlist enforcement helpers."""

from __future__ import annotations

from collections.abc import Sequence

from core.config import Settings
from core.errors import ForbiddenError


def is_email_allowed(email: str, allowed_emails: Sequence[str]) -> bool:
    """Return True if allowlist is empty or the normalized email is present."""
    normalized_allowlist = {
        str(item).strip().lower() for item in allowed_emails if str(item).strip()
    }
    if not normalized_allowlist:
        return True
    return email.strip().lower() in normalized_allowlist


def ensure_password_auth_enabled(settings: Settings) -> None:
    """Raise 403 Forbidden when password authentication is disabled in config."""
    if not bool(getattr(settings, "allow_password_auth", True)):
        raise ForbiddenError("Password authentication is disabled.")


def ensure_email_allowed(email: str, settings: Settings) -> None:
    """Raise 403 Forbidden when a non-empty allowlist excludes the target email."""
    allowed = getattr(settings, "allowed_emails", ())
    if not is_email_allowed(email, allowed):
        raise ForbiddenError("This email address is not authorized to sign in.")
