"""OIDC client registry CRUD and URI/color validation helpers (TASK-0050)."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authn.models import OAuthClientModel
from core.errors import ConflictError, NotFoundError, ValidationDomainError

_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
VALID_AUTH_METHODS = frozenset({"password", "google", "passkey"})
DEFAULT_ALLOWED_AUTH_METHODS: tuple[str, ...] = ("password", "google", "passkey")
UNSET: Any = object()


def validate_allowed_auth_methods(methods: Sequence[str] | None) -> list[str]:
    """Validate and deduplicate allowed authentication methods for an OIDC client."""
    if methods is None:
        return list(DEFAULT_ALLOWED_AUTH_METHODS)
    clean = [str(m).strip().lower() for m in methods if isinstance(m, str) and str(m).strip()]
    if not clean:
        raise ValidationDomainError("At least one allowed_auth_method is required.")
    for item in clean:
        if item not in VALID_AUTH_METHODS:
            raise ValidationDomainError(
                f"Unsupported auth method '{item}'; expected one of {sorted(VALID_AUTH_METHODS)}."
            )
    return list(dict.fromkeys(clean))


def validate_redirect_uris(redirect_uris: Sequence[str]) -> list[str]:
    """Validate and deduplicate http/https redirect URIs."""
    clean_uris = [uri.strip() for uri in redirect_uris if isinstance(uri, str) and uri.strip()]
    if not clean_uris:
        raise ValidationDomainError("At least one redirect_uri is required.")
    for uri in clean_uris:
        parts = urlsplit(uri)
        if parts.scheme not in {"http", "https"} or not parts.netloc:
            raise ValidationDomainError(f"Invalid redirect_uri '{uri}'; must use http or https.")
    return list(dict.fromkeys(clean_uris))


def validate_accent_color(accent_color: str | None) -> str | None:
    """Validate optional hex accent color (#RGB or #RRGGBB)."""
    if accent_color is None:
        return None
    cleaned = accent_color.strip()
    if not cleaned:
        return None
    if not _HEX_COLOR_RE.match(cleaned):
        raise ValidationDomainError("accent_color must be a valid hex color (#RGB or #RRGGBB).")
    return cleaned.lower()


def client_to_dict(client: OAuthClientModel) -> dict[str, Any]:
    """Serialize an OAuthClientModel into a public dictionary."""
    raw_methods = getattr(client, "allowed_auth_methods_json", None)
    methods = json.loads(raw_methods) if raw_methods else list(DEFAULT_ALLOWED_AUTH_METHODS)
    return {
        "client_id": client.client_id,
        "display_name": client.display_name,
        "logo_url": client.logo_url,
        "accent_color": client.accent_color,
        "redirect_uris": json.loads(client.redirect_uris_json),
        "allowed_scopes": json.loads(client.allowed_scopes_json),
        "allowed_auth_methods": methods,
        "is_public": client.is_public,
    }


async def register_oauth_client(
    session: AsyncSession,
    *,
    client_id: str,
    display_name: str,
    redirect_uris: Sequence[str],
    allowed_scopes: Sequence[str] = ("openid", "profile", "email", "offline_access"),
    allowed_auth_methods: Sequence[str] | None = None,
    logo_url: str | None = None,
    accent_color: str | None = None,
    is_public: bool = True,
) -> dict[str, Any]:
    """Insert a validated OAuth 2.1 / OIDC client application."""
    clean_id = client_id.strip()
    if not clean_id:
        raise ValidationDomainError("client_id must not be empty.")
    clean_uris = validate_redirect_uris(redirect_uris)
    clean_color = validate_accent_color(accent_color)
    clean_methods = validate_allowed_auth_methods(allowed_auth_methods)
    existing = await session.get(OAuthClientModel, clean_id)
    if existing is not None:
        raise ConflictError(f"OIDC client '{clean_id}' is already registered.")
    client = OAuthClientModel(
        client_id=clean_id,
        display_name=display_name.strip() or clean_id,
        logo_url=logo_url,
        accent_color=clean_color,
        redirect_uris_json=json.dumps(clean_uris),
        allowed_scopes_json=json.dumps(list(allowed_scopes)),
        allowed_auth_methods_json=json.dumps(clean_methods),
        is_public=is_public,
        client_secret_hash=None,
        created_at=datetime.now(timezone.utc),
    )
    session.add(client)
    await session.flush()
    return client_to_dict(client)


async def list_oauth_clients(session: AsyncSession) -> list[dict[str, Any]]:
    """List all registered OIDC clients ordered by client_id."""
    stmt = select(OAuthClientModel).order_by(OAuthClientModel.client_id.asc())
    rows = (await session.execute(stmt)).scalars().all()
    return [client_to_dict(row) for row in rows]


async def update_oauth_client(
    session: AsyncSession,
    *,
    client_id: str,
    display_name: str | None = None,
    redirect_uris: Sequence[str] | None = None,
    allowed_scopes: Sequence[str] | None = None,
    allowed_auth_methods: Sequence[str] | None = None,
    logo_url: Any = UNSET,
    accent_color: Any = UNSET,
    is_public: bool | None = None,
) -> dict[str, Any]:
    """Update mutable fields of a registered OIDC client."""
    client = await session.get(OAuthClientModel, client_id)
    if client is None:
        raise NotFoundError(f"Unknown OIDC client '{client_id}'.")
    if display_name is not None:
        cleaned_name = display_name.strip()
        if not cleaned_name:
            raise ValidationDomainError("display_name must not be empty.")
        client.display_name = cleaned_name
    if redirect_uris is not None:
        client.redirect_uris_json = json.dumps(validate_redirect_uris(redirect_uris))
    if allowed_scopes is not None:
        clean_scopes = [s.strip() for s in allowed_scopes if isinstance(s, str) and s.strip()]
        if not clean_scopes:
            raise ValidationDomainError("At least one allowed_scope is required.")
        client.allowed_scopes_json = json.dumps(list(dict.fromkeys(clean_scopes)))
    if allowed_auth_methods is not None:
        client.allowed_auth_methods_json = json.dumps(
            validate_allowed_auth_methods(allowed_auth_methods)
        )
    if logo_url is not UNSET:
        client.logo_url = logo_url
    if accent_color is not UNSET:
        client.accent_color = validate_accent_color(accent_color)
    if is_public is not None:
        client.is_public = bool(is_public)
    await session.flush()
    return client_to_dict(client)


async def delete_oauth_client(session: AsyncSession, *, client_id: str) -> None:
    """Delete a registered OIDC client."""
    client = await session.get(OAuthClientModel, client_id)
    if client is None:
        raise NotFoundError(f"Unknown OIDC client '{client_id}'.")
    await session.delete(client)
    await session.flush()
