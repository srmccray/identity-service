"""Workspace upstream enterprise OIDC federation service and domain-match helpers."""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from authn.models import ExternalOAuthStateModel
from authn.models_m2 import WorkspaceOidcProviderModel
from core.errors import ForbiddenError, NotFoundError, UnauthorizedError
from identity.models import LinkedIdentityModel, UserModel
from tenants.domain import normalize_role_name
from tenants.models import WorkspaceMembershipModel


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def email_matches_allowed_domains(email: str, allowed_domains: Sequence[str]) -> bool:
    """Return True iff email domain exactly matches allowed_domains (anti-spoofing)."""
    cleaned_domains = {d.strip().lower().lstrip("@") for d in allowed_domains if d.strip()}
    if not cleaned_domains:
        return True
    cleaned_email = email.strip().lower()
    if "@" not in cleaned_email:
        return False
    _local, domain = cleaned_email.rsplit("@", 1)
    return domain in cleaned_domains


class FederationService:
    """Configures and executes per-workspace upstream OIDC federation logins."""

    def __init__(
        self,
        *,
        audit_service: AuditOutboxService,
        issuer: str,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._audit = audit_service
        self._issuer = issuer.rstrip("/")
        self._transport = http_transport

    async def _require_ws_manager(
        self, session: AsyncSession, *, workspace_id: str, actor_id: str
    ) -> None:
        role = (
            await session.execute(
                select(WorkspaceMembershipModel.role).where(
                    WorkspaceMembershipModel.workspace_id == workspace_id,
                    WorkspaceMembershipModel.user_id == actor_id,
                )
            )
        ).scalar_one_or_none()
        if role not in {"owner", "admin"}:
            raise ForbiddenError("Workspace owner or admin role is required.")

    async def configure_provider(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        actor_id: str,
        name: str,
        issuer_url: str,
        client_id: str,
        client_secret: str,
        default_role: str = "viewer",
        allowed_domains: list[str] | None = None,
    ) -> dict[str, Any]:
        await self._require_ws_manager(session, workspace_id=workspace_id, actor_id=actor_id)
        domains = sorted({d.strip().lower().lstrip("@") for d in (allowed_domains or []) if d.strip()})
        clean_role = normalize_role_name(default_role)
        provider = WorkspaceOidcProviderModel(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            name=name.strip(),
            issuer_url=issuer_url.rstrip("/"),
            client_id=client_id.strip(),
            client_secret=client_secret,
            default_role=clean_role,
            allowed_domains_json=json.dumps(domains),
            created_at=datetime.now(timezone.utc),
        )
        session.add(provider)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="workspace.federation_configured",
            actor_id=actor_id,
            subject_id=provider.id,
            metadata={"workspace_id": workspace_id, "issuer_url": provider.issuer_url},
        )
        return {
            "id": provider.id,
            "workspace_id": provider.workspace_id,
            "name": provider.name,
            "issuer_url": provider.issuer_url,
            "client_id": provider.client_id,
            "default_role": provider.default_role,
            "allowed_domains": domains,
        }

    async def list_providers(
        self, session: AsyncSession, *, workspace_id: str, actor_id: str
    ) -> list[dict[str, Any]]:
        await self._require_ws_manager(session, workspace_id=workspace_id, actor_id=actor_id)
        rows = (
            await session.execute(
                select(WorkspaceOidcProviderModel).where(
                    WorkspaceOidcProviderModel.workspace_id == workspace_id
                )
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "workspace_id": r.workspace_id,
                "name": r.name,
                "issuer_url": r.issuer_url,
                "client_id": r.client_id,
                "default_role": r.default_role,
                "allowed_domains": json.loads(r.allowed_domains_json),
            }
            for r in rows
        ]

    async def start_login(
        self, session: AsyncSession, *, workspace_id: str, provider_id: str
    ) -> dict[str, Any]:
        provider = (
            await session.execute(
                select(WorkspaceOidcProviderModel).where(
                    WorkspaceOidcProviderModel.id == provider_id,
                    WorkspaceOidcProviderModel.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if provider is None:
            raise NotFoundError("Federation provider not found.")

        async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
            disc = (await client.get(f"{provider.issuer_url}/.well-known/openid-configuration")).json()
        auth_endpoint = str(disc["authorization_endpoint"])
        raw_state = f"feds_{secrets.token_urlsafe(24)}"
        nonce = secrets.token_urlsafe(16)
        now = datetime.now(timezone.utc)
        callback_url = (
            f"{self._issuer}/v1/workspaces/{workspace_id}/federation/oidc/{provider_id}/callback"
        )
        session.add(
            ExternalOAuthStateModel(
                id=str(uuid.uuid4()),
                state_hash=hashlib.sha256(raw_state.encode("utf-8")).hexdigest(),
                provider=f"ws_oidc:{provider_id}",
                flow_type="workspace_federation",
                redirect_uri=callback_url,
                oidc_query_json=json.dumps({"nonce": nonce}),
                expires_at=now + timedelta(minutes=10),
                created_at=now,
            )
        )
        await session.flush()
        query = urlencode(
            {
                "client_id": provider.client_id,
                "redirect_uri": callback_url,
                "response_type": "code",
                "scope": "openid email profile",
                "state": raw_state,
                "nonce": nonce,
            }
        )
        return {"authorization_url": f"{auth_endpoint}?{query}", "state": raw_state}

    async def handle_callback(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        provider_id: str,
        code: str,
        state: str,
    ) -> dict[str, Any]:
        provider = (
            await session.execute(
                select(WorkspaceOidcProviderModel).where(
                    WorkspaceOidcProviderModel.id == provider_id,
                    WorkspaceOidcProviderModel.workspace_id == workspace_id,
                )
            )
        ).scalar_one_or_none()
        if provider is None:
            raise NotFoundError("Federation provider not found.")

        state_hash = hashlib.sha256(state.strip().encode("utf-8")).hexdigest()
        state_row = (
            await session.execute(
                select(ExternalOAuthStateModel).where(
                    ExternalOAuthStateModel.state_hash == state_hash,
                    ExternalOAuthStateModel.provider == f"ws_oidc:{provider_id}",
                )
            )
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if state_row is None or state_row.consumed_at is not None or _ensure_utc(state_row.expires_at) <= now:
            raise UnauthorizedError("Invalid or expired federation state.")
        state_row.consumed_at = now
        expected_nonce = json.loads(state_row.oidc_query_json or "{}").get("nonce")

        async with httpx.AsyncClient(transport=self._transport, timeout=10.0) as client:
            disc = (await client.get(f"{provider.issuer_url}/.well-known/openid-configuration")).json()
            token_resp = await client.post(
                str(disc["token_endpoint"]),
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": state_row.redirect_uri or "",
                    "client_id": provider.client_id,
                    "client_secret": provider.client_secret,
                },
            )
            if token_resp.status_code != 200:
                raise UnauthorizedError("Upstream OIDC token exchange failed.")
            id_token = str(token_resp.json().get("id_token") or "")
            jwks = (await client.get(str(disc["jwks_uri"]))).json()

        claims = self._verify_upstream_id_token(id_token, jwks, provider, expected_nonce)
        email = str(claims.get("email") or "").strip().lower()
        upstream_sub = str(claims["sub"])
        allowed_domains = list(json.loads(provider.allowed_domains_json))
        if not email or not email_matches_allowed_domains(email, allowed_domains):
            raise ForbiddenError("Email domain is not allowed for this workspace IdP.")

        user = (
            await session.execute(select(UserModel).where(UserModel.email == email))
        ).scalar_one_or_none()
        if user is None:
            user = UserModel(
                id=str(uuid.uuid4()),
                email=email,
                email_verified=bool(claims.get("email_verified", True)),
                password_hash=None,
                is_active=True,
                created_at=now,
                updated_at=now,
            )
            session.add(user)
            await session.flush()

        linked = (
            await session.execute(
                select(LinkedIdentityModel).where(
                    LinkedIdentityModel.provider == f"oidc:{provider.id}",
                    LinkedIdentityModel.provider_subject == upstream_sub,
                )
            )
        ).scalar_one_or_none()
        if linked is None:
            session.add(
                LinkedIdentityModel(
                    id=str(uuid.uuid4()),
                    user_id=user.id,
                    provider=f"oidc:{provider.id}",
                    provider_subject=upstream_sub,
                    email=email,
                    created_at=now,
                )
            )

        membership = (
            await session.execute(
                select(WorkspaceMembershipModel).where(
                    WorkspaceMembershipModel.workspace_id == workspace_id,
                    WorkspaceMembershipModel.user_id == user.id,
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            membership = WorkspaceMembershipModel(
                id=str(uuid.uuid4()),
                workspace_id=workspace_id,
                user_id=user.id,
                role=provider.default_role,
                created_at=now,
            )
            session.add(membership)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="workspace.federation_login",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"workspace_id": workspace_id, "provider_id": provider_id},
        )
        return {
            "user_id": user.id,
            "email": user.email,
            "workspace_id": workspace_id,
            "role": membership.role,
        }

    @staticmethod
    def _verify_upstream_id_token(
        id_token: str,
        jwks: dict[str, Any],
        provider: WorkspaceOidcProviderModel,
        expected_nonce: str | None,
    ) -> dict[str, Any]:
        if not id_token:
            raise UnauthorizedError("Missing upstream id_token.")
        try:
            header = jwt.get_unverified_header(id_token)
            kid = header.get("kid")
            alg = str(header.get("alg") or "")
            jwk_entry = next((k for k in jwks.get("keys", []) if k.get("kid") == kid), None)
            if jwk_entry is None:
                raise UnauthorizedError("Unknown upstream signing key.")
            algo_cls = jwt.algorithms.get_default_algorithms()[alg]
            public_key = algo_cls.from_jwk(json.dumps(jwk_entry))
            claims = jwt.decode(
                id_token,
                public_key,
                algorithms=[alg],
                issuer=provider.issuer_url,
                audience=provider.client_id,
                options={"require": ["iss", "sub", "aud", "exp"]},
            )
        except UnauthorizedError:
            raise
        except Exception as exc:
            raise UnauthorizedError(f"Upstream id_token verification failed: {exc}") from exc
        if expected_nonce and claims.get("nonce") != expected_nonce:
            raise UnauthorizedError("Upstream id_token nonce mismatch.")
        return dict(claims)
