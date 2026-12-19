"""Application service for shared workspaces, memberships, and single-use invitations."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from core.errors import ConflictError, NotFoundError
from identity.models import UserModel
from tenants.domain import (
    ensure_not_last_owner,
    ensure_workspace_manager,
    ensure_workspace_member,
    normalize_role_name,
    normalize_workspace_name,
    normalize_workspace_slug,
)
from tenants.invitations import (
    ensure_utc,
    generate_invitation_token,
    hash_invitation_token,
    validate_invitation_acceptance,
)
from tenants.models import (
    WorkspaceInvitationModel,
    WorkspaceMembershipModel,
    WorkspaceModel,
)


def _serialize_workspace(ws: WorkspaceModel, role: str) -> dict[str, Any]:
    return {
        "id": ws.id,
        "name": ws.name,
        "slug": ws.slug,
        "role": role,
        "created_by": ws.created_by,
        "created_at": ensure_utc(ws.created_at).isoformat(),
    }


def _serialize_invitation(inv: WorkspaceInvitationModel) -> dict[str, Any]:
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


class TenantService:
    """Manages optional shared workspaces, membership isolation, and invitations."""

    def __init__(self, *, audit_service: AuditOutboxService) -> None:
        self._audit = audit_service

    async def _load_membership_map(self, session: AsyncSession, workspace_id: str) -> dict[str, str]:
        stmt = select(WorkspaceMembershipModel).where(
            WorkspaceMembershipModel.workspace_id == workspace_id
        )
        rows = (await session.execute(stmt)).scalars().all()
        return {row.user_id: row.role for row in rows}

    async def get_membership_role(
        self, session: AsyncSession, *, workspace_id: str, user_id: str
    ) -> str | None:
        stmt = select(WorkspaceMembershipModel.role).where(
            WorkspaceMembershipModel.workspace_id == workspace_id,
            WorkspaceMembershipModel.user_id == user_id,
        )
        return (await session.execute(stmt)).scalar_one_or_none()

    async def create_workspace(
        self, session: AsyncSession, *, actor_id: str, name: str, slug: str
    ) -> dict[str, Any]:
        clean_name = normalize_workspace_name(name)
        clean_slug = normalize_workspace_slug(slug)
        existing = (
            await session.execute(select(WorkspaceModel).where(WorkspaceModel.slug == clean_slug))
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Workspace slug {clean_slug!r} is already taken.")

        now = datetime.now(timezone.utc)
        ws = WorkspaceModel(
            id=str(uuid.uuid4()),
            name=clean_name,
            slug=clean_slug,
            created_by=actor_id,
            created_at=now,
            updated_at=now,
        )
        membership = WorkspaceMembershipModel(
            id=str(uuid.uuid4()),
            workspace_id=ws.id,
            user_id=actor_id,
            role="owner",
            created_at=now,
        )
        session.add(ws)
        session.add(membership)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="workspace.created",
            actor_id=actor_id,
            subject_id=ws.id,
            metadata={"slug": ws.slug, "name": ws.name},
        )
        return _serialize_workspace(ws, "owner")

    async def list_user_workspaces(self, session: AsyncSession, *, user_id: str) -> list[dict[str, Any]]:
        stmt = (
            select(WorkspaceModel, WorkspaceMembershipModel.role)
            .join(WorkspaceMembershipModel, WorkspaceMembershipModel.workspace_id == WorkspaceModel.id)
            .where(WorkspaceMembershipModel.user_id == user_id)
            .order_by(WorkspaceModel.created_at.asc())
        )
        rows = (await session.execute(stmt)).all()
        return [_serialize_workspace(ws, role) for ws, role in rows]

    async def list_members(
        self, session: AsyncSession, *, workspace_id: str, actor_id: str
    ) -> list[dict[str, Any]]:
        memberships = await self._load_membership_map(session, workspace_id)
        ensure_workspace_member(memberships, actor_id)
        stmt = (
            select(WorkspaceMembershipModel, UserModel.email)
            .join(UserModel, UserModel.id == WorkspaceMembershipModel.user_id)
            .where(WorkspaceMembershipModel.workspace_id == workspace_id)
            .order_by(WorkspaceMembershipModel.created_at.asc())
        )
        rows = (await session.execute(stmt)).all()
        return [
            {
                "id": m.id,
                "workspace_id": m.workspace_id,
                "user_id": m.user_id,
                "email": email,
                "role": m.role,
                "created_at": ensure_utc(m.created_at).isoformat(),
            }
            for m, email in rows
        ]

    async def update_member_role(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        actor_id: str,
        member_user_id: str,
        new_role: str,
    ) -> dict[str, Any]:
        clean_role = normalize_role_name(new_role)
        memberships = await self._load_membership_map(session, workspace_id)
        ensure_workspace_manager(memberships, actor_id)
        row = (
            await session.execute(
                select(WorkspaceMembershipModel).where(
                    WorkspaceMembershipModel.workspace_id == workspace_id,
                    WorkspaceMembershipModel.user_id == member_user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Workspace member not found.")
        if row.role == "owner" and clean_role != "owner":
            ensure_not_last_owner(memberships, member_user_id)
        row.role = clean_role
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="workspace.member_role_updated",
            actor_id=actor_id,
            subject_id=member_user_id,
            metadata={"workspace_id": workspace_id, "role": clean_role},
        )
        return {
            "id": row.id,
            "workspace_id": row.workspace_id,
            "user_id": row.user_id,
            "role": row.role,
        }

    async def remove_member(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        actor_id: str,
        member_user_id: str,
    ) -> None:
        memberships = await self._load_membership_map(session, workspace_id)
        if actor_id != member_user_id:
            ensure_workspace_manager(memberships, actor_id)
        else:
            ensure_workspace_member(memberships, actor_id)
        row = (
            await session.execute(
                select(WorkspaceMembershipModel).where(
                    WorkspaceMembershipModel.workspace_id == workspace_id,
                    WorkspaceMembershipModel.user_id == member_user_id,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFoundError("Workspace member not found.")
        ensure_not_last_owner(memberships, member_user_id)
        await session.delete(row)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="workspace.member_removed",
            actor_id=actor_id,
            subject_id=member_user_id,
            metadata={"workspace_id": workspace_id},
        )
        await self._audit.enqueue_webhook(
            session,
            event_type="workspace.member_removed",
            data={"workspace_id": workspace_id, "user_id": member_user_id},
        )

    async def create_invitation(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        actor_id: str,
        email: str,
        role: str = "viewer",
        ttl_hours: int = 72,
        issuer: str = "https://auth.stephenmccray.com",
    ) -> dict[str, Any]:
        memberships = await self._load_membership_map(session, workspace_id)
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
        await self._audit.append_event(
            session,
            event_type="workspace.invitation_created",
            actor_id=actor_id,
            subject_id=inv.id,
            metadata={"workspace_id": workspace_id, "email": clean_email, "role": clean_role},
        )
        data = _serialize_invitation(inv)
        data["token"] = raw_token
        data["invite_url"] = f"{issuer.rstrip('/')}/workspaces?invite={raw_token}"
        return data

    async def list_invitations(
        self, session: AsyncSession, *, workspace_id: str, actor_id: str
    ) -> list[dict[str, Any]]:
        memberships = await self._load_membership_map(session, workspace_id)
        ensure_workspace_manager(memberships, actor_id)
        stmt = (
            select(WorkspaceInvitationModel)
            .where(WorkspaceInvitationModel.workspace_id == workspace_id)
            .order_by(WorkspaceInvitationModel.created_at.desc())
        )
        rows = (await session.execute(stmt)).scalars().all()
        return [_serialize_invitation(row) for row in rows]

    async def revoke_invitation(
        self, session: AsyncSession, *, workspace_id: str, actor_id: str, invitation_id: str
    ) -> None:
        memberships = await self._load_membership_map(session, workspace_id)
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

    async def accept_invitation(
        self, session: AsyncSession, *, actor_id: str, raw_token: str
    ) -> dict[str, Any]:
        user = (
            await session.execute(select(UserModel).where(UserModel.id == actor_id))
        ).scalar_one_or_none()
        if user is None:
            raise NotFoundError("User not found.")
        digest = hash_invitation_token(raw_token)
        inv = (
            await session.execute(
                select(WorkspaceInvitationModel).where(
                    WorkspaceInvitationModel.token_hash == digest
                )
            )
        ).scalar_one_or_none()
        if inv is None:
            from core.errors import BadRequestError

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
        await self._audit.append_event(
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
