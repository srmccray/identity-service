"""Session lifecycle service for portal SSO cookies and rotating refresh token families."""

from __future__ import annotations

import json
import secrets
import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authn.models import PortalSessionModel, RefreshFamilyModel, RefreshTokenModel
from authn.ports import AuditPort
from authn.session_tokens import (
    collect_active_sessions,
    ensure_utc,
    hash_token,
    insert_refresh_family,
    revoke_family_tokens,
)
from core.errors import NotFoundError, UnauthorizedError


class SessionService:
    """Manages central httpOnly portal sessions and rotating refresh-token families."""

    def __init__(self, audit_service: AuditPort | None = None) -> None:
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

    async def create_portal_session(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        amr: Sequence[str] = ("pwd",),
        ttl_hours: int = 24,
    ) -> tuple[str, PortalSessionModel]:
        """Create a persisted portal SSO session and return (raw_token, model)."""
        raw_token = secrets.token_urlsafe(32)
        now = datetime.now(timezone.utc)
        portal_session = PortalSessionModel(
            id=str(uuid.uuid4()),
            session_token_hash=hash_token(raw_token),
            user_id=user_id,
            amr_json=json.dumps(list(amr)),
            expires_at=now + timedelta(hours=ttl_hours),
            created_at=now,
        )
        session.add(portal_session)
        await session.flush()
        await self._emit_audit(
            session,
            event_type="auth.portal_session_created",
            actor_id=user_id,
            subject_id=user_id,
            metadata={"portal_session_id": portal_session.id, "amr": list(amr)},
        )
        return raw_token, portal_session

    async def resolve_portal_session(
        self,
        session: AsyncSession,
        raw_token: str,
    ) -> PortalSessionModel | None:
        """Resolve an active, unexpired, non-revoked portal session from its raw cookie token."""
        if not isinstance(raw_token, str) or not raw_token.strip():
            return None
        row = (
            await session.execute(
                select(PortalSessionModel).where(PortalSessionModel.session_token_hash == hash_token(raw_token))
            )
        ).scalar_one_or_none()
        if row is None or row.revoked_at is not None:
            return None
        if ensure_utc(row.expires_at) <= datetime.now(timezone.utc):
            return None
        return row

    async def revoke_portal_session(self, session: AsyncSession, raw_token: str) -> None:
        """Revoke an active portal session if present."""
        if not isinstance(raw_token, str) or not raw_token.strip():
            return
        row = (
            await session.execute(
                select(PortalSessionModel).where(PortalSessionModel.session_token_hash == hash_token(raw_token))
            )
        ).scalar_one_or_none()
        if row is None or row.revoked_at is not None:
            return
        row.revoked_at = datetime.now(timezone.utc)
        await session.flush()
        await self._emit_audit(
            session,
            event_type="auth.portal_session_revoked",
            actor_id=row.user_id,
            subject_id=row.user_id,
            metadata={"portal_session_id": row.id},
        )

    async def create_refresh_family(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        client_id: str,
        user_agent: str | None = None,
        ttl_days: int = 30,
    ) -> tuple[str, RefreshFamilyModel]:
        """Create a new refresh-token session family and its initial single-use token."""
        return await insert_refresh_family(
            session, user_id=user_id, client_id=client_id,
            user_agent=user_agent, ttl_days=ttl_days,
        )

    async def rotate_refresh_token(
        self, session: AsyncSession, *, raw_token: str,
        client_id: str | None = None, ttl_days: int = 30,
    ) -> tuple[RefreshFamilyModel, str]:
        """Rotate a single-use refresh token, revoking the entire family on replay."""
        if not isinstance(raw_token, str) or not raw_token.strip():
            raise UnauthorizedError("Invalid refresh token.")

        token = (
            await session.execute(
                select(RefreshTokenModel).where(RefreshTokenModel.token_hash == hash_token(raw_token))
            )
        ).scalar_one_or_none()
        if token is None:
            raise UnauthorizedError("Invalid refresh token.")
        family = await session.get(RefreshFamilyModel, token.family_id)
        if family is None:
            raise UnauthorizedError("Invalid refresh token.")
        if client_id is not None and family.client_id != client_id:
            raise UnauthorizedError("Refresh token does not belong to this client.")

        now = datetime.now(timezone.utc)
        if token.consumed_at is not None and family.revoked_at is None:
            await revoke_family_tokens(session, family=family, now=now)
            await self._emit_audit(
                session, event_type="auth.refresh_replay_detected",
                actor_id=family.user_id, subject_id=family.user_id,
                metadata={"family_id": family.id, "token_id": token.id, "client_id": family.client_id},
            )
            await session.commit()
            raise UnauthorizedError("Refresh token replay detected; session family revoked.")

        if family.revoked_at is not None or token.revoked_at is not None:
            raise UnauthorizedError("Refresh token family has been revoked.")
        if ensure_utc(token.expires_at) <= now:
            raise UnauthorizedError("Refresh token has expired.")

        token.consumed_at = now
        next_raw_token = secrets.token_urlsafe(32)
        session.add(RefreshTokenModel(
            id=str(uuid.uuid4()), family_id=family.id,
            token_hash=hash_token(next_raw_token), parent_token_id=token.id,
            expires_at=now + timedelta(days=ttl_days), created_at=now,
        ))
        await session.flush()
        return family, next_raw_token

    async def list_user_sessions(
        self, session: AsyncSession, *, user_id: str
    ) -> list[dict[str, Any]]:
        """List active refresh session families and portal sessions for a user."""
        return await collect_active_sessions(session, user_id=user_id, now=datetime.now(timezone.utc))

    async def revoke_session_family(
        self, session: AsyncSession, *, user_id: str, family_id: str
    ) -> None:
        """Revoke a specific refresh family or portal session owned by user_id."""
        now = datetime.now(timezone.utc)
        family = (
            await session.execute(
                select(RefreshFamilyModel).where(
                    RefreshFamilyModel.id == family_id, RefreshFamilyModel.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if family is not None:
            await revoke_family_tokens(session, family=family, now=now)
            await session.flush()
            await self._emit_audit(
                session, event_type="auth.session_revoked", actor_id=user_id,
                subject_id=user_id, metadata={"session_id": family_id, "kind": "refresh_family"},
            )
            return

        portal = (
            await session.execute(
                select(PortalSessionModel).where(
                    PortalSessionModel.id == family_id, PortalSessionModel.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if portal is not None:
            if portal.revoked_at is None:
                portal.revoked_at = now
                await session.flush()
                await self._emit_audit(
                    session, event_type="auth.session_revoked", actor_id=user_id,
                    subject_id=user_id, metadata={"session_id": family_id, "kind": "portal_session"},
                )
            return
        raise NotFoundError("Session was not found.")

    async def _revoke_sessions_matching(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        event_type: str,
        keep_portal_session_id: str | None = None,
        keep_family_id: str | None = None,
    ) -> int:
        now = datetime.now(timezone.utc)
        revoked_count = 0
        families_stmt = select(RefreshFamilyModel).where(
            RefreshFamilyModel.user_id == user_id, RefreshFamilyModel.revoked_at.is_(None)
        )
        if keep_family_id is not None:
            families_stmt = families_stmt.where(RefreshFamilyModel.id != keep_family_id)
        for family in (await session.execute(families_stmt)).scalars().all():
            await revoke_family_tokens(session, family=family, now=now)
            revoked_count += 1

        portals_stmt = select(PortalSessionModel).where(
            PortalSessionModel.user_id == user_id, PortalSessionModel.revoked_at.is_(None)
        )
        if keep_portal_session_id is not None:
            portals_stmt = portals_stmt.where(PortalSessionModel.id != keep_portal_session_id)
        for portal in (await session.execute(portals_stmt)).scalars().all():
            portal.revoked_at = now
            revoked_count += 1

        await session.flush()
        await self._emit_audit(
            session, event_type=event_type, actor_id=user_id,
            subject_id=user_id, metadata={"revoked_count": revoked_count},
        )
        return revoked_count

    async def revoke_other_sessions(
        self, session: AsyncSession, *, user_id: str,
        keep_portal_session_id: str | None = None, keep_family_id: str | None = None,
    ) -> int:
        """Revoke all active refresh families and portal sessions except kept IDs."""
        return await self._revoke_sessions_matching(
            session, user_id=user_id, event_type="auth.other_sessions_revoked",
            keep_portal_session_id=keep_portal_session_id, keep_family_id=keep_family_id,
        )

    async def revoke_all_user_sessions(self, session: AsyncSession, *, user_id: str) -> int:
        """Revoke every active refresh family and portal session for a user."""
        return await self._revoke_sessions_matching(
            session, user_id=user_id, event_type="auth.all_sessions_revoked"
        )
