"""Pure helpers and DB operations for single-use hashed workspace invitations."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from core.errors import BadRequestError, NotFoundError
from identity.models import UserModel
from tenants.domain import ensure_workspace_manager, normalize_role_name
from tenants.models import WorkspaceInvitationModel, WorkspaceMembershipModel


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive datetimes (e.g. SQLite round-trips) to UTC-aware."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_invitation_token() -> tuple[str, str]:
    """Return (raw_token, sha256_hex_digest) for a single-use workspace invitation."""
    raw = f"wsinv_{secrets.token_urlsafe(32)}"
    return raw, hash_invitation_token(raw)


def hash_invitation_token(raw_token: str) -> str:
    """Return the lowercase SHA-256 hex digest of an invitation token."""
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def validate_invitation_acceptance(
    *,
    invited_email: str,
    accepting_email: str,
    expires_at: datetime,
    accepted_at: datetime | None,
    revoked_at: datetime | None,
    now: datetime | None = None,
) -> None:
    """Validate that a workspace invitation is active, unexpired, and matches caller email."""
    current = ensure_utc(now) if now is not None else datetime.now(timezone.utc)
    if accepted_at is not None:
        raise BadRequestError("Invitation token has already been used.")
    if revoked_at is not None:
        raise BadRequestError("Invitation token has been revoked.")
    if ensure_utc(expires_at) <= current:
        raise BadRequestError("Invitation token has expired.")
    if invited_email.strip().lower() != accepting_email.strip().lower():
        raise BadRequestError("Invitation email does not match the signed-in account.")


def serialize_invitation(inv: WorkspaceInvitationModel) -> dict[str, Any]:
    """Serialize a workspace invitation row for API responses (excluding token hash)."""
    return {
        "id": inv.id,
        "workspace_id": inv.workspace_id,
        "email": inv.email,
        "role": inv.role,
        "invited_by": inv.invited_by,
        "expires_at": ensure_utc(inv.expires_at).isoformat(),
        "accepted_at": ensure_utc(inv.accepted_at).isoformat() if inv.accepted_at else None,
        "revoked_at": ensure_utc(inv.revoked_at).isoformat() if inv.revoked_at else None,
        "created_at": ensure_utc(inv.created_at).isoformat(),
    }


async def create_invitation_record(
    session: AsyncSession,
    *,
    audit_service: AuditOutboxService,
    memberships: dict[str, str],
    workspace_id: str,
    actor_id: str,
    email: str,
    role: str = "viewer",
    ttl_hours: int = 72,
    issuer: str = "https://auth.stephenmccray.com",
) -> dict[str, Any]:
    ensure_workspace_manager(memberships, actor_id)
    clean_email = email.strip().lower()
    clean_role = normalize_role_name(role)
    raw_token, token_hash = generate_invitation_token()
    now = datetime.now(timezone.utc)
    inv = WorkspaceInvitationModel(
        id=str(uuid.uuid4()),
        workspace_id=workspace_id,
        email=clean_email,
        role=clean_role,
        token_hash=token_hash,
        invited_by=actor_id,
        expires_at=now + timedelta(hours=max(1, ttl_hours)),
        created_at=now,
    )
    session.add(inv)
    await session.flush()
    await audit_service.append_event(
        session,
        event_type="workspace.invitation_created",
        actor_id=actor_id,
        subject_id=inv.id,
        metadata={"workspace_id": workspace_id, "email": clean_email, "role": clean_role},
    )
    data = serialize_invitation(inv)
    data["token"] = raw_token
    data["invite_url"] = f"{issuer.rstrip('/')}/workspaces?invite={raw_token}"
    return data


async def list_invitation_records(
    session: AsyncSession,
    *,
    memberships: dict[str, str],
    workspace_id: str,
    actor_id: str,
) -> list[dict[str, Any]]:
    ensure_workspace_manager(memberships, actor_id)
    stmt = (
        select(WorkspaceInvitationModel)
        .where(WorkspaceInvitationModel.workspace_id == workspace_id)
        .order_by(WorkspaceInvitationModel.created_at.desc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [serialize_invitation(row) for row in rows]


async def revoke_invitation_record(
    session: AsyncSession,
    *,
    memberships: dict[str, str],
    workspace_id: str,
    actor_id: str,
    invitation_id: str,
) -> None:
    ensure_workspace_manager(memberships, actor_id)
    inv = (
        await session.execute(
            select(WorkspaceInvitationModel).where(
                WorkspaceInvitationModel.id == invitation_id,
                WorkspaceInvitationModel.workspace_id == workspace_id,
            )
        )
    ).scalar_one_or_none()
    if inv is None:
        raise NotFoundError("Invitation not found.")
    inv.revoked_at = datetime.now(timezone.utc)
    await session.flush()


async def accept_invitation_record(
    session: AsyncSession,
    *,
    audit_service: AuditOutboxService,
    actor_id: str,
    raw_token: str,
) -> dict[str, Any]:
    user = (
        await session.execute(select(UserModel).where(UserModel.id == actor_id))
    ).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User not found.")
    digest = hash_invitation_token(raw_token)
    inv = (
        await session.execute(
            select(WorkspaceInvitationModel).where(WorkspaceInvitationModel.token_hash == digest)
        )
    ).scalar_one_or_none()
    if inv is None:
        raise BadRequestError("Invalid invitation token.")

    now = datetime.now(timezone.utc)
    validate_invitation_acceptance(
        invited_email=inv.email,
        accepting_email=user.email,
        expires_at=inv.expires_at,
        accepted_at=inv.accepted_at,
        revoked_at=inv.revoked_at,
        now=now,
    )
    existing = (
        await session.execute(
            select(WorkspaceMembershipModel).where(
                WorkspaceMembershipModel.workspace_id == inv.workspace_id,
                WorkspaceMembershipModel.user_id == actor_id,
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = WorkspaceMembershipModel(
            id=str(uuid.uuid4()),
            workspace_id=inv.workspace_id,
            user_id=actor_id,
            role=inv.role,
            created_at=now,
        )
        session.add(existing)
    inv.accepted_at = now
    await session.flush()
    await audit_service.append_event(
        session,
        event_type="workspace.member_added",
        actor_id=actor_id,
        subject_id=actor_id,
        metadata={"workspace_id": inv.workspace_id, "role": existing.role},
    )
    return {
        "workspace_id": inv.workspace_id,
        "user_id": actor_id,
        "role": existing.role,
    }
