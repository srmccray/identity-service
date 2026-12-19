"""Application service for workspace/app RBAC roles, bindings, and policy evaluation."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from audit.service import AuditOutboxService
from authz.domain import (
    BUILTIN_ROLE_PERMISSIONS,
    evaluate_permission,
    normalize_permissions,
    resolve_effective_permissions,
)
from authz.models import RbacRoleBindingModel, RbacRoleModel
from core.errors import ConflictError, ForbiddenError, NotFoundError
from tenants.domain import normalize_role_name
from tenants.models import WorkspaceMembershipModel


class AuthzService:
    """Coordinates custom RBAC role management, bindings, and deterministic evaluation."""

    def __init__(self, *, audit_service: AuditOutboxService) -> None:
        self._audit = audit_service

    async def _require_manager(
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

    async def _load_custom_roles(
        self,
        session: AsyncSession,
        *,
        workspace_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, list[str]]:
        stmt = select(RbacRoleModel).where(RbacRoleModel.workspace_id == workspace_id)
        if client_id is not None:
            stmt = stmt.where(RbacRoleModel.client_id == client_id)
        else:
            stmt = stmt.where(RbacRoleModel.client_id.is_(None))
        rows = (await session.execute(stmt)).scalars().all()
        return {row.name: list(json.loads(row.permissions_json)) for row in rows}

    async def create_workspace_role(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        actor_id: str,
        name: str,
        permissions: list[str],
    ) -> dict[str, Any]:
        await self._require_manager(session, workspace_id=workspace_id, actor_id=actor_id)
        clean_name = normalize_role_name(name)
        clean_perms = normalize_permissions(permissions)

        existing = (
            await session.execute(
                select(RbacRoleModel).where(
                    RbacRoleModel.workspace_id == workspace_id,
                    RbacRoleModel.client_id.is_(None),
                    RbacRoleModel.name == clean_name,
                )
            )
        ).scalar_one_or_none()
        if existing is not None:
            raise ConflictError(f"Role {clean_name!r} already exists in this workspace.")

        row = RbacRoleModel(
            id=str(uuid.uuid4()),
            workspace_id=workspace_id,
            client_id=None,
            name=clean_name,
            permissions_json=json.dumps(clean_perms),
            created_at=datetime.now(timezone.utc),
        )
        session.add(row)
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="authz.role_created",
            actor_id=actor_id,
            subject_id=row.id,
            metadata={"workspace_id": workspace_id, "name": clean_name, "permissions": clean_perms},
        )
        return {
            "id": row.id,
            "workspace_id": workspace_id,
            "name": clean_name,
            "permissions": clean_perms,
        }

    async def list_workspace_roles(
        self, session: AsyncSession, *, workspace_id: str, actor_id: str
    ) -> list[dict[str, Any]]:
        member_role = (
            await session.execute(
                select(WorkspaceMembershipModel.role).where(
                    WorkspaceMembershipModel.workspace_id == workspace_id,
                    WorkspaceMembershipModel.user_id == actor_id,
                )
            )
        ).scalar_one_or_none()
        if not member_role:
            raise ForbiddenError("Not a member of this workspace.")

        items: list[dict[str, Any]] = [
            {
                "name": role_name,
                "builtin": True,
                "permissions": sorted(perms),
            }
            for role_name, perms in sorted(BUILTIN_ROLE_PERMISSIONS.items())
        ]
        custom = await self._load_custom_roles(session, workspace_id=workspace_id)
        for role_name, perms in sorted(custom.items()):
            items.append({"name": role_name, "builtin": False, "permissions": perms})
        return items

    async def assign_workspace_role(
        self,
        session: AsyncSession,
        *,
        workspace_id: str,
        actor_id: str,
        member_user_id: str,
        role_name: str,
    ) -> dict[str, Any]:
        await self._require_manager(session, workspace_id=workspace_id, actor_id=actor_id)
        clean_role = normalize_role_name(role_name)
        custom_roles = await self._load_custom_roles(session, workspace_id=workspace_id)
        if clean_role not in BUILTIN_ROLE_PERMISSIONS and clean_role not in custom_roles:
            raise NotFoundError(f"Role {clean_role!r} not found in this workspace.")

        membership = (
            await session.execute(
                select(WorkspaceMembershipModel).where(
                    WorkspaceMembershipModel.workspace_id == workspace_id,
                    WorkspaceMembershipModel.user_id == member_user_id,
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            raise NotFoundError("Workspace member not found.")
        membership.role = clean_role

        existing = (
            await session.execute(
                select(RbacRoleBindingModel).where(
                    RbacRoleBindingModel.subject_id == member_user_id,
                    RbacRoleBindingModel.workspace_id == workspace_id,
                    RbacRoleBindingModel.client_id.is_(None),
                    RbacRoleBindingModel.role_name == clean_role,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(
                RbacRoleBindingModel(
                    id=str(uuid.uuid4()),
                    subject_id=member_user_id,
                    subject_type="user",
                    workspace_id=workspace_id,
                    client_id=None,
                    role_name=clean_role,
                    created_at=datetime.now(timezone.utc),
                )
            )
        await session.flush()
        await self._audit.append_event(
            session,
            event_type="authz.role_assigned",
            actor_id=actor_id,
            subject_id=member_user_id,
            metadata={"workspace_id": workspace_id, "role": clean_role},
        )
        return {
            "workspace_id": workspace_id,
            "user_id": member_user_id,
            "role": clean_role,
        }

    async def resolve_subject_context(
        self,
        session: AsyncSession,
        *,
        subject_id: str,
        workspace_id: str | None = None,
        client_id: str | None = None,
    ) -> tuple[list[str], list[str]]:
        roles: set[str] = set()
        if workspace_id is not None:
            membership_role = (
                await session.execute(
                    select(WorkspaceMembershipModel.role).where(
                        WorkspaceMembershipModel.workspace_id == workspace_id,
                        WorkspaceMembershipModel.user_id == subject_id,
                    )
                )
            ).scalar_one_or_none()
            if membership_role:
                roles.add(membership_role)

        stmt = select(RbacRoleBindingModel.role_name).where(
            RbacRoleBindingModel.subject_id == subject_id,
            RbacRoleBindingModel.workspace_id == workspace_id,
        )
        if client_id is not None:
            stmt = stmt.where(RbacRoleBindingModel.client_id == client_id)
        else:
            stmt = stmt.where(RbacRoleBindingModel.client_id.is_(None))
        for bound_role in (await session.execute(stmt)).scalars().all():
            roles.add(bound_role)

        custom_roles = await self._load_custom_roles(
            session, workspace_id=workspace_id, client_id=client_id
        )
        sorted_roles = sorted(roles)
        effective_perms = resolve_effective_permissions(sorted_roles, custom_roles)
        return sorted_roles, effective_perms

    async def evaluate(
        self,
        session: AsyncSession,
        *,
        subject_id: str,
        permission: str,
        workspace_id: str | None = None,
        client_id: str | None = None,
    ) -> dict[str, Any]:
        roles, permissions = await self.resolve_subject_context(
            session,
            subject_id=subject_id,
            workspace_id=workspace_id,
            client_id=client_id,
        )
        allowed = evaluate_permission(permissions, permission)
        return {
            "allowed": allowed,
            "subject_id": subject_id,
            "workspace_id": workspace_id,
            "permission": permission.strip().lower(),
            "roles": roles,
            "permissions": permissions,
        }
