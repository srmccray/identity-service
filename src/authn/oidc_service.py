"""OIDC Authorization Server service for client registry, PKCE codes, and token exchange."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from authn.keyring import Ed25519Keyring
from authn.models import AuthorizationCodeModel, OAuthClientModel
from authn.oidc_clients import (
    UNSET,
    client_to_dict,
    delete_oauth_client,
    list_oauth_clients,
    register_oauth_client,
    update_oauth_client,
)
from authn.pkce import validate_code_challenge, verify_pkce_s256
from authn.ports import AuditPort, IdentityPort
from authn.session_service import SessionService
from core.errors import BadRequestError, NotFoundError, UnauthorizedError


def _hash_code(raw_code: str) -> str:
    return hashlib.sha256(raw_code.encode("utf-8")).hexdigest()


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class OidcService:
    """Coordinates OAuth 2.1 / OIDC clients, S256 PKCE codes, and token issuance."""

    def __init__(
        self,
        keyring: Ed25519Keyring,
        session_service: SessionService,
        identity_service: IdentityPort,
        audit_service: AuditPort | None = None,
    ) -> None:
        self._keyring = keyring
        self._sessions = session_service
        self._identity = identity_service
        self._audit = audit_service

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

    async def register_client(
        self,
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
        """Register an OAuth 2.1 / OIDC client application."""
        result = await register_oauth_client(
            session, client_id=client_id, display_name=display_name,
            redirect_uris=redirect_uris, allowed_scopes=allowed_scopes,
            allowed_auth_methods=allowed_auth_methods,
            logo_url=logo_url, accent_color=accent_color, is_public=is_public,
        )
        await self._emit_audit(
            session, event_type="oidc.client_registered",
            subject_id=result["client_id"], metadata={"redirect_uris": result["redirect_uris"]},
        )
        return result

    async def get_client_branding(
        self, session: AsyncSession, *, client_id: str
    ) -> dict[str, Any]:
        """Return public branding and allowed redirect URIs for a registered OIDC client."""
        client = await session.get(OAuthClientModel, client_id)
        if client is None:
            raise NotFoundError(f"Unknown OIDC client '{client_id}'.")
        return client_to_dict(client)

    async def list_clients(self, session: AsyncSession) -> list[dict[str, Any]]:
        """List all registered OIDC clients ordered by client_id."""
        return await list_oauth_clients(session)

    async def update_client(
        self,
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
        """Update mutable fields of a registered OIDC client and emit an audit event."""
        result = await update_oauth_client(
            session, client_id=client_id, display_name=display_name,
            redirect_uris=redirect_uris, allowed_scopes=allowed_scopes,
            allowed_auth_methods=allowed_auth_methods,
            logo_url=logo_url, accent_color=accent_color, is_public=is_public,
        )
        await self._emit_audit(
            session, event_type="oidc.client_updated", subject_id=client_id,
            metadata={"redirect_uris": result["redirect_uris"]},
        )
        return result

    async def delete_client(self, session: AsyncSession, *, client_id: str) -> None:
        """Delete a registered OIDC client and emit an audit event."""
        await delete_oauth_client(session, client_id=client_id)
        await self._emit_audit(
            session, event_type="oidc.client_deleted", subject_id=client_id, metadata={}
        )

    async def ensure_client_allows_auth_method(
        self, session: AsyncSession, *, client_id: str | None, method: str
    ) -> None:
        """Reject authentication attempts using a method disallowed by the target OIDC client."""
        if not client_id:
            return
        client = await session.get(OAuthClientModel, client_id)
        if client is None:
            return
        allowed = set(json.loads(getattr(client, "allowed_auth_methods_json", '["password","google","passkey"]')))
        if method not in allowed:
            raise BadRequestError(f"Authentication method '{method}' is not enabled for this client.")

    async def validate_authorize_request(
        self,
        session: AsyncSession,
        *,
        client_id: str,
        redirect_uri: str,
        response_type: str,
        code_challenge: str | None,
        code_challenge_method: str | None,
        scope: str,
    ) -> OAuthClientModel:
        """Validate client_id, exact redirect_uri, response_type=code, S256 PKCE, and scopes."""
        client = await session.get(OAuthClientModel, client_id)
        if client is None:
            raise BadRequestError("Unknown client_id.")
        if redirect_uri not in json.loads(client.redirect_uris_json):
            raise BadRequestError("redirect_uri is not registered for this client.")
        if response_type != "code":
            raise BadRequestError("Unsupported response_type; only 'code' is supported.")
        if code_challenge_method != "S256" or not code_challenge:
            raise BadRequestError("S256 PKCE code_challenge is required.")
        validate_code_challenge(code_challenge)
        allowed_scopes = set(json.loads(client.allowed_scopes_json))
        requested_scopes = [item for item in scope.split() if item]
        if not requested_scopes or not set(requested_scopes).issubset(allowed_scopes):
            raise BadRequestError("Requested scope is not permitted for this client.")
        return client

    async def issue_authorization_code(
        self,
        session: AsyncSession,
        *,
        client_id: str,
        user_id: str,
        redirect_uri: str,
        code_challenge: str,
        scope: str,
        nonce: str | None = None,
        amr: Sequence[str] = ("pwd",),
        ttl_seconds: int = 300,
    ) -> str:
        """Persist a short-lived single-use authorization code bound to S256 PKCE."""
        raw_code = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        record = AuthorizationCodeModel(
            id=str(uuid.uuid4()),
            code_hash=_hash_code(raw_code),
            client_id=client_id,
            user_id=user_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            code_challenge_method="S256",
            nonce=nonce,
            scope=" ".join(scope.split()),
            amr_json=json.dumps(list(amr)),
            expires_at=now + timedelta(seconds=ttl_seconds),
            consumed_at=None,
            created_at=now,
        )
        session.add(record)
        await session.flush()
        await self._emit_audit(
            session, event_type="oidc.authorization_code_issued",
            actor_id=user_id, subject_id=client_id, metadata={"scope": record.scope},
        )
        return raw_code

    async def exchange_authorization_code(
        self,
        session: AsyncSession,
        *,
        client_id: str,
        code: str,
        redirect_uri: str,
        code_verifier: str,
        user_agent: str | None = None,
        access_ttl_seconds: int = 900,
    ) -> dict[str, Any]:
        """Validate PKCE S256 verifier, consume code once, and mint OIDC tokens."""
        if not code or not code_verifier:
            raise BadRequestError("Missing authorization code or code_verifier.")
        row = (
            await session.execute(
                select(AuthorizationCodeModel).where(AuthorizationCodeModel.code_hash == _hash_code(code))
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if (
            row is None
            or row.consumed_at is not None
            or _ensure_utc(row.expires_at) <= now
            or row.client_id != client_id
            or row.redirect_uri != redirect_uri
        ):
            raise BadRequestError("Invalid, expired, or already used authorization code.")
        if not verify_pkce_s256(code_verifier, row.code_challenge):
            raise BadRequestError("PKCE code_verifier does not match code_challenge.")

        consume_stmt = (
            update(AuthorizationCodeModel)
            .where(AuthorizationCodeModel.id == row.id, AuthorizationCodeModel.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        if cast(CursorResult[Any], await session.execute(consume_stmt)).rowcount != 1:
            raise BadRequestError("Authorization code has already been consumed.")

        try:
            profile = await self._identity.get_user_profile(session, user_id=row.user_id)
        except NotFoundError as exc:
            raise UnauthorizedError("Account is disabled.") from exc
        if not profile.is_active:
            raise UnauthorizedError("Account is disabled.")

        amr_list: list[str] = json.loads(row.amr_json)
        scopes = row.scope.split()
        raw_refresh, _family = await self._sessions.create_refresh_family(
            session, user_id=profile.id, client_id=client_id, user_agent=user_agent
        )
        access_token = self._keyring.mint_access_token(
            sub=profile.id, aud=client_id, email=profile.email,
            scopes=scopes, amr=amr_list, expires_in_seconds=access_ttl_seconds,
        )
        payload: dict[str, Any] = {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": access_ttl_seconds,
            "refresh_token": raw_refresh,
            "scope": row.scope,
        }
        if "openid" in scopes:
            payload["id_token"] = self._keyring.mint_id_token(
                sub=profile.id, aud=client_id, email=profile.email,
                email_verified=profile.email_verified, nonce=row.nonce,
                amr=amr_list, expires_in_seconds=access_ttl_seconds,
            )
        await self._emit_audit(
            session, event_type="oidc.token_exchanged",
            actor_id=profile.id, subject_id=client_id, metadata={"grant_type": "authorization_code"},
        )
        return payload

    async def exchange_refresh_token(
        self, session: AsyncSession, *, client_id: str, refresh_token: str, access_ttl_seconds: int = 900,
    ) -> dict[str, Any]:
        """Rotate a single-use refresh token and mint a fresh EdDSA access token."""
        family, next_refresh = await self._sessions.rotate_refresh_token(
            session, raw_token=refresh_token, client_id=client_id
        )
        try:
            profile = await self._identity.get_user_profile(session, user_id=family.user_id)
        except NotFoundError as exc:
            raise UnauthorizedError("Account is disabled.") from exc
        if not profile.is_active:
            raise UnauthorizedError("Account is disabled.")
        access_token = self._keyring.mint_access_token(
            sub=profile.id, aud=family.client_id, email=profile.email, expires_in_seconds=access_ttl_seconds,
        )
        await self._emit_audit(
            session, event_type="oidc.token_exchanged",
            actor_id=profile.id, subject_id=family.client_id, metadata={"grant_type": "refresh_token"},
        )
        return {"access_token": access_token, "token_type": "Bearer", "expires_in": access_ttl_seconds, "refresh_token": next_refresh}
