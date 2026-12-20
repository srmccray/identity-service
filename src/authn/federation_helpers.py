"""Pure domain helpers and provisioning utilities for upstream OIDC federation."""

from __future__ import annotations

import json
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any

import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from authn.models_m2 import WorkspaceOidcProviderModel
from core.errors import UnauthorizedError
from identity.models import LinkedIdentityModel, UserModel
from tenants.models import WorkspaceMembershipModel


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes to timezone-aware UTC."""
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


def verify_upstream_id_token(
    id_token: str,
    jwks: dict[str, Any],
    provider: WorkspaceOidcProviderModel,
    expected_nonce: str | None,
) -> dict[str, Any]:
    """Verify upstream IdP id_token signature, issuer, audience, expiry, and nonce."""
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


async def provision_federated_member(
    session: AsyncSession,
    *,
    audit_service: AuditOutboxService,
    workspace_id: str,
    provider: WorkspaceOidcProviderModel,
    email: str,
    upstream_sub: str,
    email_verified: bool,
    now: datetime,
) -> dict[str, Any]:
    """Upsert federated user, linked identity, and workspace membership."""
    user = (
        await session.execute(select(UserModel).where(UserModel.email == email))
    ).scalar_one_or_none()
    if user is None:
        user = UserModel(
            id=str(uuid.uuid4()),
            email=email,
            email_verified=email_verified,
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
    await audit_service.append_event(
        session,
        event_type="workspace.federation_login",
        actor_id=user.id,
        subject_id=user.id,
        metadata={"workspace_id": workspace_id, "provider_id": provider.id},
    )
    return {
        "user_id": user.id,
        "email": user.email,
        "workspace_id": workspace_id,
        "role": membership.role,
    }
