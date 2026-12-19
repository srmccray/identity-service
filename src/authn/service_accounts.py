"""M2M service accounts, rotatable prefix-tagged API keys, and scope-subset token issuance."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from authn.keyring import Ed25519Keyring
from authn.models_m2 import ServiceAccountApiKeyModel, ServiceAccountModel
from core.errors import BadRequestError, NotFoundError, UnauthorizedError


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_api_key() -> tuple[str, str, str]:
    """Return (raw_key, lookup_prefix, sha256_hash) with prefix format ids_live_<prefix>_<secret>."""
    prefix = f"ids_live_{secrets.token_hex(4)}"
    secret = secrets.token_urlsafe(24)
    raw = f"{prefix}_{secret}"
    return raw, prefix, hash_api_key(raw)


def hash_api_key(raw_key: str) -> str:
    """Return lowercase SHA-256 hex digest of an API key."""
    return hashlib.sha256(raw_key.strip().encode("utf-8")).hexdigest()


def extract_api_key_prefix(raw_key: str) -> str | None:
    """Extract ids_live_<hex> prefix from a raw API key."""
    parts = raw_key.strip().split("_", 3)
    if len(parts) < 4 or parts[0] != "ids" or parts[1] != "live":
        return None
    return "_".join(parts[:3])


def resolve_m2m_scopes(granted_scopes: Sequence[str], requested_scopes: Sequence[str]) -> list[str]:
    """Enforce that requested scopes are a strict subset of granted scopes."""
    granted = {s.strip() for s in granted_scopes if s.strip()}
    requested = [s.strip() for s in requested_scopes if s.strip()]
    if not requested:
        return sorted(granted)
    disallowed = sorted({s for s in requested if s not in granted})
    if disallowed:
        raise BadRequestError(f"Requested scopes are not permitted: {', '.join(disallowed)}")
    return sorted(set(requested))


class ServiceAccountService:
    """Manages scoped M2M service accounts, rotatable API keys, and token exchanges."""

    def __init__(self, *, audit_service: AuditOutboxService, keyring: Ed25519Keyring) -> None:
        self._audit = audit_service
        self._keyring = keyring

    async def create_service_account(
        self,
        session: AsyncSession,
        *,
        actor_id: str,
        name: str,
        allowed_scopes: list[str],
        allowed_audiences: list[str] | None = None,
        workspace_id: str | None = None,
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise BadRequestError("Service account name is required.")
        scopes = sorted({s.strip() for s in allowed_scopes if s.strip()})
        audiences = sorted({a.strip() for a in (allowed_audiences or [self._keyring.issuer]) if a.strip()})
        sa = ServiceAccountModel(
            id=str(uuid.uuid4()),
            name=clean_name,
            workspace_id=workspace_id,
            allowed_scopes_json=json.dumps(scopes),
            allowed_audiences_json=json.dumps(audiences),
            is_active=True,
            created_by=actor_id,
            created_at=datetime.now(timezone.utc),
        )
        session.add(sa)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="m2m.service_account_created",
            actor_id=actor_id,
            subject_id=sa.id,
            metadata={"name": sa.name, "scopes": scopes},
        )
        return {
            "id": sa.id,
            "name": sa.name,
            "workspace_id": sa.workspace_id,
            "allowed_scopes": scopes,
            "allowed_audiences": audiences,
            "is_active": sa.is_active,
        }

    async def list_service_accounts(self, session: AsyncSession) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                select(ServiceAccountModel).order_by(ServiceAccountModel.created_at.asc())
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "name": r.name,
                "workspace_id": r.workspace_id,
                "allowed_scopes": json.loads(r.allowed_scopes_json),
                "allowed_audiences": json.loads(r.allowed_audiences_json),
                "is_active": r.is_active,
            }
            for r in rows
        ]

    async def create_api_key(
        self,
        session: AsyncSession,
        *,
        actor_id: str,
        service_account_id: str,
        label: str = "default",
        expires_in_days: int | None = None,
    ) -> dict[str, Any]:
        sa = (
            await session.execute(
                select(ServiceAccountModel).where(ServiceAccountModel.id == service_account_id)
            )
        ).scalar_one_or_none()
        if sa is None:
            raise NotFoundError("Service account not found.")
        raw_key, key_prefix, key_hash = generate_api_key()
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(days=expires_in_days) if expires_in_days else None
        key = ServiceAccountApiKeyModel(
            id=str(uuid.uuid4()),
            service_account_id=sa.id,
            label=label.strip()[:128] or "default",
            key_prefix=key_prefix,
            key_hash=key_hash,
            expires_at=expires_at,
            created_at=now,
        )
        session.add(key)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="m2m.api_key_created",
            actor_id=actor_id,
            subject_id=key.id,
            metadata={"service_account_id": sa.id, "key_prefix": key_prefix},
        )
        return {
            "id": key.id,
            "service_account_id": sa.id,
            "label": key.label,
            "key_prefix": key.key_prefix,
            "api_key": raw_key,
            "expires_at": _ensure_utc(expires_at).isoformat() if expires_at else None,
        }

    async def list_api_keys(
        self, session: AsyncSession, *, service_account_id: str
    ) -> list[dict[str, Any]]:
        rows = (
            await session.execute(
                select(ServiceAccountApiKeyModel)
                .where(ServiceAccountApiKeyModel.service_account_id == service_account_id)
                .order_by(ServiceAccountApiKeyModel.created_at.asc())
            )
        ).scalars().all()
        return [
            {
                "id": r.id,
                "label": r.label,
                "key_prefix": r.key_prefix,
                "expires_at": _ensure_utc(r.expires_at).isoformat() if r.expires_at else None,
                "revoked_at": _ensure_utc(r.revoked_at).isoformat() if r.revoked_at else None,
            }
            for r in rows
        ]

    async def revoke_api_key(
        self,
        session: AsyncSession,
        *,
        actor_id: str,
        service_account_id: str,
        key_id: str,
    ) -> None:
        key = (
            await session.execute(
                select(ServiceAccountApiKeyModel).where(
                    ServiceAccountApiKeyModel.id == key_id,
                    ServiceAccountApiKeyModel.service_account_id == service_account_id,
                )
            )
        ).scalar_one_or_none()
        if key is None:
            raise NotFoundError("API key not found.")
        key.revoked_at = datetime.now(timezone.utc)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="m2m.api_key_revoked",
            actor_id=actor_id,
            subject_id=key.id,
            metadata={"service_account_id": service_account_id, "key_prefix": key.key_prefix},
        )

    async def exchange_api_key(
        self,
        session: AsyncSession,
        *,
        raw_api_key: str,
        requested_scope: str | None = None,
        requested_audience: str | None = None,
    ) -> dict[str, Any]:
        prefix = extract_api_key_prefix(raw_api_key)
        if not prefix:
            raise UnauthorizedError("Invalid API key format.")
        key = (
            await session.execute(
                select(ServiceAccountApiKeyModel).where(
                    ServiceAccountApiKeyModel.key_prefix == prefix
                )
            )
        ).scalar_one_or_none()
        if key is None:
            raise UnauthorizedError("Invalid API key.")
        if not hmac.compare_digest(key.key_hash, hash_api_key(raw_api_key)):
            raise UnauthorizedError("Invalid API key.")
        now = datetime.now(timezone.utc)
        if key.revoked_at is not None:
            raise UnauthorizedError("API key has been revoked.")
        if key.expires_at is not None and _ensure_utc(key.expires_at) <= now:
            raise UnauthorizedError("API key has expired.")

        sa = (
            await session.execute(
                select(ServiceAccountModel).where(ServiceAccountModel.id == key.service_account_id)
            )
        ).scalar_one_or_none()
        if sa is None or not sa.is_active:
            raise UnauthorizedError("Service account is inactive.")

        allowed_scopes = list(json.loads(sa.allowed_scopes_json))
        allowed_audiences = list(json.loads(sa.allowed_audiences_json))
        requested_list = requested_scope.split() if requested_scope else []
        minted_scopes = resolve_m2m_scopes(allowed_scopes, requested_list)

        aud = requested_audience or (allowed_audiences[0] if allowed_audiences else self._keyring.issuer)
        if allowed_audiences and aud not in allowed_audiences:
            raise BadRequestError(f"Audience {aud!r} is not permitted for this service account.")

        token = self._keyring.mint_access_token(
            sub=f"sa:{sa.id}",
            aud=aud,
            scopes=minted_scopes,
            workspace_id=sa.workspace_id,
            amr=("m2m",),
            expires_in_seconds=900,
        )
        return {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": 900,
            "scope": " ".join(minted_scopes),
            "aud": aud,
        }
