"""Refresh-token hashing, timestamp, and family persistence helpers (TASK-0050)."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from authn.models import PortalSessionModel, RefreshFamilyModel, RefreshTokenModel


def hash_token(raw_token: str) -> str:
    """Hash a raw opaque session or refresh token using SHA-256."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def ensure_utc(dt: datetime) -> datetime:
    """Normalize a datetime to timezone-aware UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


async def revoke_family_tokens(
    session: AsyncSession,
    *,
    family: RefreshFamilyModel,
    now: datetime,
) -> None:
    """Mark a refresh family and all its unrevoked tokens as revoked."""
    if family.revoked_at is None:
        family.revoked_at = now
    await session.execute(
        update(RefreshTokenModel)
        .where(RefreshTokenModel.family_id == family.id, RefreshTokenModel.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def insert_refresh_family(
    session: AsyncSession,
    *,
    user_id: str,
    client_id: str,
    user_agent: str | None = None,
    ttl_days: int = 30,
) -> tuple[str, RefreshFamilyModel]:
    """Persist a new refresh-token family and initial single-use token."""
    now = datetime.now(timezone.utc)
    family = RefreshFamilyModel(
        id=str(uuid.uuid4()),
        user_id=user_id,
        client_id=client_id,
        user_agent=user_agent[:512] if user_agent else None,
        created_at=now,
    )
    raw_token = secrets.token_urlsafe(32)
    initial_token = RefreshTokenModel(
        id=str(uuid.uuid4()),
        family_id=family.id,
        token_hash=hash_token(raw_token),
        parent_token_id=None,
        expires_at=now + timedelta(days=ttl_days),
        created_at=now,
    )
    session.add(family)
    session.add(initial_token)
    await session.flush()
    return raw_token, family


async def collect_active_sessions(
    session: AsyncSession,
    *,
    user_id: str,
    now: datetime,
) -> list[dict[str, Any]]:
    """Query active refresh session families and portal SSO sessions for user_id."""
    items: list[dict[str, Any]] = []
    families = (
        await session.execute(
            select(RefreshFamilyModel)
            .where(RefreshFamilyModel.user_id == user_id, RefreshFamilyModel.revoked_at.is_(None))
            .order_by(RefreshFamilyModel.created_at.desc())
        )
    ).scalars().all()
    for family in families:
        latest_exp = (
            await session.execute(
                select(RefreshTokenModel.expires_at)
                .where(
                    RefreshTokenModel.family_id == family.id,
                    RefreshTokenModel.revoked_at.is_(None),
                    RefreshTokenModel.consumed_at.is_(None),
                )
                .order_by(RefreshTokenModel.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest_exp is None or ensure_utc(latest_exp) <= now:
            continue
        items.append({
            "id": family.id,
            "kind": "refresh_family",
            "client_id": family.client_id,
            "user_agent": family.user_agent,
            "created_at": ensure_utc(family.created_at).isoformat(),
            "expires_at": ensure_utc(latest_exp).isoformat(),
        })

    portals = (
        await session.execute(
            select(PortalSessionModel)
            .where(PortalSessionModel.user_id == user_id, PortalSessionModel.revoked_at.is_(None))
            .order_by(PortalSessionModel.created_at.desc())
        )
    ).scalars().all()
    for portal in portals:
        if ensure_utc(portal.expires_at) <= now:
            continue
        items.append({
            "id": portal.id,
            "kind": "portal_session",
            "client_id": "portal",
            "user_agent": None,
            "created_at": ensure_utc(portal.created_at).isoformat(),
            "expires_at": ensure_utc(portal.expires_at).isoformat(),
        })
    return items
