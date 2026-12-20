"""Shared constants, token verification adapters, and pure helpers for Google OAuth."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Protocol
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx

from core.errors import BadRequestError

if TYPE_CHECKING:
    from core.config import Settings

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"


def resolve_google_endpoints(settings: Settings) -> tuple[str, str, str]:
    """Return configured (auth_url, token_url, tokeninfo_url) defaulting to Google prod."""
    return (
        settings.google_auth_url.strip() or GOOGLE_AUTH_URL,
        settings.google_token_url.strip() or GOOGLE_TOKEN_URL,
        settings.google_tokeninfo_url.strip() or GOOGLE_TOKENINFO_URL,
    )


class GoogleIdTokenVerifier(Protocol):
    """Port verifying a Google ID token and returning validated claims."""

    async def verify(self, id_token: str, *, client_id: str) -> dict[str, Any]: ...


class TokeninfoGoogleVerifier:
    """HTTP verifier validating Google ID tokens via Google tokeninfo endpoint."""

    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        *,
        tokeninfo_url: str = GOOGLE_TOKENINFO_URL,
    ) -> None:
        self._transport = transport
        self._tokeninfo_url = tokeninfo_url

    async def verify(self, id_token: str, *, client_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
            resp = await client.get(self._tokeninfo_url, params={"id_token": id_token})
        if resp.status_code != 200:
            raise BadRequestError("Invalid Google ID token.")
        claims = resp.json()
        if claims.get("aud") != client_id:
            raise BadRequestError("Google ID token audience mismatch.")
        return claims


@dataclass(frozen=True, slots=True)
class GoogleCallbackResult:
    """Outcome produced by handling a Google OAuth callback."""

    redirect_url: str | None = None
    portal_session_token: str | None = None
    json_payload: dict[str, Any] | None = None


def hash_state(raw_state: str) -> str:
    """Return SHA-256 hex digest for an OAuth state token."""
    return hashlib.sha256(raw_state.encode("utf-8")).hexdigest()


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a naive or aware datetime to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def append_query(url: str, params: dict[str, str]) -> str:
    """Merge query parameters into a URL while preserving existing keys."""
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.update(params)
    return urlunparse(parsed._replace(query=urlencode(query)))


def validate_safe_redirect(redirect_uri: str | None, allowed_origins: list[str]) -> str | None:
    """Accept relative single-slash paths or allowlisted HTTP(S) origins."""
    if redirect_uri is None or not redirect_uri.strip():
        return None
    candidate = redirect_uri.strip()
    if candidate.startswith("/") and not candidate.startswith("//"):
        return candidate
    parsed = urlparse(candidate)
    if parsed.scheme in {"http", "https"} and parsed.netloc:
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin in allowed_origins:
            return candidate
    raise BadRequestError("Invalid redirect_uri.")


def build_google_auth_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    auth_url: str = GOOGLE_AUTH_URL,
) -> str:
    """Build the Google OAuth 2.0 authorization redirect URL."""
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "access_type": "online",
        "prompt": "select_account",
    }
    return f"{auth_url}?{urlencode(params)}"


async def exchange_google_code(
    *,
    code: str,
    client_id: str,
    client_secret: str,
    callback_uri: str,
    token_url: str = GOOGLE_TOKEN_URL,
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    """Exchange a Google authorization code for a raw ID token string."""
    async with httpx.AsyncClient(transport=transport, timeout=10.0) as client:
        resp = await client.post(
            token_url,
            data={
                "code": code,
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": callback_uri,
                "grant_type": "authorization_code",
            },
        )
    if resp.status_code != 200:
        raise BadRequestError("Google token exchange failed.")
    id_token = resp.json().get("id_token")
    if not isinstance(id_token, str) or not id_token:
        raise BadRequestError("Google response did not include an id_token.")
    return id_token
