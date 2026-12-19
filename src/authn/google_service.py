"""Google OAuth/OIDC social login, browser-bound linking, and safe unlinking service."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol, cast
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import httpx
from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from authn.keyring import Ed25519Keyring
from authn.models import ExternalOAuthStateModel, PortalSessionModel
from authn.oidc_service import OidcService
from authn.ports import AuditPort, ExternalIdentityPort, IdentityPort
from authn.session_service import SessionService
from core.access_policy import is_email_allowed
from core.config import Settings
from core.errors import BadRequestError, ConflictError

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO_URL = "https://oauth2.googleapis.com/tokeninfo"


class GoogleIdTokenVerifier(Protocol):
    """Port verifying a Google ID token and returning validated claims."""

    async def verify(self, id_token: str, *, client_id: str) -> dict[str, Any]: ...


class TokeninfoGoogleVerifier:
    """HTTP verifier validating Google ID tokens via Google tokeninfo endpoint."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def verify(self, id_token: str, *, client_id: str) -> dict[str, Any]:
        async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
            resp = await client.get(GOOGLE_TOKENINFO_URL, params={"id_token": id_token})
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


def _hash_state(raw_state: str) -> str:
    return hashlib.sha256(raw_state.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def append_query(url: str, params: dict[str, str]) -> str:
    parsed = urlparse(url)
    query = dict(parse_qsl(parsed.query, keep_blank_values=True))
    query.update(params)
    return urlunparse(parsed._replace(query=urlencode(query)))


def _validate_safe_redirect(redirect_uri: str | None, allowed_origins: list[str]) -> str | None:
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


class GoogleAuthService:
    """Coordinates Postgres-persisted Google OAuth state, login, linking, and unlinking."""

    def __init__(
        self,
        *,
        settings: Settings,
        keyring: Ed25519Keyring,
        session_service: SessionService,
        oidc_service: OidcService,
        identity_service: IdentityPort,
        external_identity_service: ExternalIdentityPort,
        audit_service: AuditPort | None = None,
        http_transport: httpx.AsyncBaseTransport | None = None,
        id_token_verifier: GoogleIdTokenVerifier | None = None,
    ) -> None:
        self._settings = settings
        self._keyring = keyring
        self._sessions = session_service
        self._oidc = oidc_service
        self._identity = identity_service
        self._external = external_identity_service
        self._audit = audit_service
        self._transport = http_transport
        self._verifier = (
            id_token_verifier
            if id_token_verifier is not None
            else TokeninfoGoogleVerifier(transport=http_transport)
        )

    def _require_configured(self) -> tuple[str, str, str]:
        if not self._settings.google_client_id or not self._settings.google_client_secret:
            raise BadRequestError("Google OAuth is not configured.")
        return (
            self._settings.google_client_id,
            self._settings.google_client_secret,
            self._settings.google_redirect_uri,
        )

    async def _emit_audit(
        self, session: AsyncSession, *, event_type: str,
        actor_id: str | None = None, subject_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if self._audit is not None:
            await self._audit.append_event(
                session, event_type=event_type, actor_id=actor_id,
                subject_id=subject_id, metadata=metadata,
            )

    def _build_auth_url(self, *, client_id: str, redirect_uri: str, state: str) -> str:
        params = {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "access_type": "online",
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    async def _create_oauth_state(
        self, session: AsyncSession, *, flow_type: str, redirect_uri: str | None,
        user_id: str | None = None, portal_session_id: str | None = None,
        oidc_query: dict[str, str] | None = None,
    ) -> str:
        raw_state = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        session.add(ExternalOAuthStateModel(
            id=str(uuid.uuid4()), state_hash=_hash_state(raw_state), provider="google",
            flow_type=flow_type, initiating_user_id=user_id, initiating_session_id=portal_session_id,
            redirect_uri=redirect_uri, oidc_query_json=json.dumps(oidc_query) if oidc_query else None,
            expires_at=now + timedelta(minutes=5), consumed_at=None, created_at=now,
        ))
        await session.flush()
        return raw_state

    async def start_login(
        self, session: AsyncSession, *, redirect_uri: str | None = None,
        oidc_query: dict[str, str] | None = None,
    ) -> str:
        """Create single-use login state and return Google authorization URL."""
        client_id, _, callback_uri = self._require_configured()
        safe_redirect = _validate_safe_redirect(redirect_uri, self._settings.cors_origins)
        raw_state = await self._create_oauth_state(
            session, flow_type="login", redirect_uri=safe_redirect, oidc_query=oidc_query
        )
        return self._build_auth_url(client_id=client_id, redirect_uri=callback_uri, state=raw_state)

    async def start_link(
        self, session: AsyncSession, *, user_id: str, portal_session_id: str,
        redirect_uri: str | None = None,
    ) -> str:
        """Create browser-session-bound link state and return Google authorization URL."""
        client_id, _, callback_uri = self._require_configured()
        profile = await self._identity.get_user_profile(session, user_id=user_id)
        linked = getattr(profile, "linked_identities", [])
        if any(getattr(item, "provider", None) == "google" for item in linked):
            raise ConflictError("Google account is already linked.")
        safe_redirect = _validate_safe_redirect(redirect_uri, self._settings.cors_origins) or "/account"
        raw_state = await self._create_oauth_state(
            session, flow_type="link", redirect_uri=safe_redirect,
            user_id=user_id, portal_session_id=portal_session_id,
        )
        return self._build_auth_url(client_id=client_id, redirect_uri=callback_uri, state=raw_state)

    async def _exchange_code(self, *, code: str, client_id: str, client_secret: str, callback_uri: str) -> str:
        async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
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

    async def handle_callback(
        self,
        session: AsyncSession,
        *,
        code: str | None,
        state: str | None,
        error: str | None,
        current_portal_session: PortalSessionModel | None,
    ) -> GoogleCallbackResult:
        """Process Google OAuth callback, enforcing verified email and link session binding."""
        if error:
            raise BadRequestError(f"Google authentication failed: {error}")
        if not code or not state:
            raise BadRequestError("Missing required OAuth callback parameters.")

        state_row = (
            await session.execute(
                select(ExternalOAuthStateModel).where(
                    ExternalOAuthStateModel.state_hash == _hash_state(state),
                    ExternalOAuthStateModel.provider == "google",
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if (
            state_row is None
            or state_row.consumed_at is not None
            or _ensure_utc(state_row.expires_at) <= now
        ):
            raise BadRequestError("Invalid or expired OAuth state.")

        res = cast(
            CursorResult[Any],
            await session.execute(
                update(ExternalOAuthStateModel)
                .where(ExternalOAuthStateModel.id == state_row.id, ExternalOAuthStateModel.consumed_at.is_(None))
                .values(consumed_at=now)
            ),
        )
        if res.rowcount != 1:
            raise BadRequestError("OAuth state has already been consumed.")

        if state_row.flow_type == "link":
            target_redirect = state_row.redirect_uri or "/account"
            if (
                current_portal_session is None
                or current_portal_session.user_id != state_row.initiating_user_id
                or current_portal_session.id != state_row.initiating_session_id
            ):
                await self._emit_audit(
                    session,
                    event_type="auth.google_link_rejected",
                    actor_id=current_portal_session.user_id if current_portal_session else None,
                    subject_id=state_row.initiating_user_id,
                    metadata={"reason": "session_mismatch"},
                )
                await session.commit()
                return GoogleCallbackResult(redirect_url=append_query(target_redirect, {"error": "session_mismatch"}))

        client_id, client_secret, callback_uri = self._require_configured()
        id_token = await self._exchange_code(
            code=code, client_id=client_id, client_secret=client_secret, callback_uri=callback_uri
        )
        claims = await self._verifier.verify(id_token, client_id=client_id)
        google_sub = str(claims.get("sub") or "").strip()
        email = str(claims.get("email") or "").strip()
        email_verified_raw = claims.get("email_verified")
        email_verified = email_verified_raw is True or str(email_verified_raw).lower() == "true"

        if not google_sub or not email or not email_verified:
            raise BadRequestError("Google account email must be present and verified.")

        if not is_email_allowed(email, self._settings.allowed_emails):
            target_redirect = (state_row.redirect_uri or "/account") if state_row.flow_type == "link" else "/login"
            await self._emit_audit(
                session,
                event_type="auth.google_login_denied",
                actor_id=current_portal_session.user_id if current_portal_session else None,
                subject_id=state_row.initiating_user_id,
                metadata={"reason": "email_not_allowed", "flow_type": state_row.flow_type},
            )
            await session.commit()
            return GoogleCallbackResult(redirect_url=append_query(target_redirect, {"error": "access_denied"}))

        if state_row.flow_type == "link":
            target_redirect = state_row.redirect_uri or "/account"
            assert state_row.initiating_user_id is not None
            try:
                await self._external.link_external_identity(
                    session,
                    user_id=state_row.initiating_user_id,
                    provider="google",
                    provider_subject=google_sub,
                    email=email,
                )
            except ConflictError as exc:
                err_code = "already_linked_other" if "already_linked_other" in str(exc) else "already_linked"
                return GoogleCallbackResult(redirect_url=append_query(target_redirect, {"error": err_code}))
            return GoogleCallbackResult(redirect_url=append_query(target_redirect, {"linked": "success"}))

        profile = await self._external.find_or_create_external_user(
            session,
            provider="google",
            provider_subject=google_sub,
            email=email,
            email_verified=email_verified,
        )
        raw_portal_token, _ = await self._sessions.create_portal_session(
            session, user_id=profile.id, amr=("google",)
        )

        if state_row.oidc_query_json:
            oidc_q: dict[str, str] = json.loads(state_row.oidc_query_json)
            await self._oidc.validate_authorize_request(
                session,
                client_id=oidc_q.get("client_id", ""),
                redirect_uri=oidc_q.get("redirect_uri", ""),
                response_type=oidc_q.get("response_type", "code"),
                code_challenge=oidc_q.get("code_challenge"),
                code_challenge_method=oidc_q.get("code_challenge_method"),
                scope=oidc_q.get("scope", "openid profile email"),
            )
            auth_code = await self._oidc.issue_authorization_code(
                session,
                client_id=oidc_q["client_id"],
                user_id=profile.id,
                redirect_uri=oidc_q["redirect_uri"],
                code_challenge=oidc_q["code_challenge"],
                scope=oidc_q.get("scope", "openid profile email"),
                nonce=oidc_q.get("nonce"),
                amr=("google",),
            )
            params: dict[str, str] = {"code": auth_code}
            if oidc_q.get("state"):
                params["state"] = oidc_q["state"]
            return GoogleCallbackResult(
                redirect_url=append_query(oidc_q["redirect_uri"], params),
                portal_session_token=raw_portal_token,
            )

        if state_row.redirect_uri:
            return GoogleCallbackResult(
                redirect_url=state_row.redirect_uri,
                portal_session_token=raw_portal_token,
            )

        access_token = self._keyring.mint_access_token(
            sub=profile.id,
            aud=self._settings.issuer,
            email=profile.email,
            amr=("google",),
        )
        return GoogleCallbackResult(
            portal_session_token=raw_portal_token,
            json_payload={
                "access_token": access_token, "token_type": "Bearer", "expires_in": 900,
                "user": {
                    "id": profile.id, "email": profile.email,
                    "email_verified": profile.email_verified, "has_password": profile.has_password,
                },
            },
        )

    async def unlink_provider(
        self, session: AsyncSession, *, user_id: str, provider: str
    ) -> None:
        """Unlink an external identity provider while preventing sole-factor lockout."""
        await self._external.unlink_external_identity(
            session, user_id=user_id, provider=provider
        )
