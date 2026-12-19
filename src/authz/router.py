"""HTTP frontdoor router for workspace/app RBAC roles, policy evaluation, and workspace tokens."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authn.keyring import Ed25519Keyring
from authz.service import AuthzService
from core.errors import ForbiddenError
from identity.models import UserModel
from tenants.service import TenantService


class CreateRoleRequest(BaseModel):
    name: str
    permissions: list[str]


class AssignRoleRequest(BaseModel):
    role: str


class EvaluatePolicyRequest(BaseModel):
    subject_id: str
    permission: str
    workspace_id: str | None = None
    client_id: str | None = None


class WorkspaceTokenRequest(BaseModel):
    workspace_id: str
    client_id: str | None = None


def create_authz_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for RBAC role management, evaluation, and workspace tokens."""
    router = APIRouter(tags=["authz"])

    @router.post("/v1/workspaces/{workspace_id}/roles", status_code=201)
    async def create_role(
        workspace_id: str,
        payload: CreateRoleRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: AuthzService = request.app.state.authz_service
        created = await svc.create_workspace_role(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            name=payload.name,
            permissions=payload.permissions,
        )
        await session.commit()
        return created

    @router.get("/v1/workspaces/{workspace_id}/roles", status_code=200)
    async def list_roles(
        workspace_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: AuthzService = request.app.state.authz_service
        items = await svc.list_workspace_roles(
            session, workspace_id=workspace_id, actor_id=user_id
        )
        return {"items": items}

    @router.post("/v1/workspaces/{workspace_id}/members/{member_user_id}/roles", status_code=200)
    async def assign_role(
        workspace_id: str,
        member_user_id: str,
        payload: AssignRoleRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: AuthzService = request.app.state.authz_service
        assigned = await svc.assign_workspace_role(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            member_user_id=member_user_id,
            role_name=payload.role,
        )
        await session.commit()
        return assigned

    @router.post("/v1/authz/evaluate", status_code=200)
    async def evaluate_policy(
        payload: EvaluatePolicyRequest,
        request: Request,
        _user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: AuthzService = request.app.state.authz_service
        return await svc.evaluate(
            session,
            subject_id=payload.subject_id,
            permission=payload.permission,
            workspace_id=payload.workspace_id,
            client_id=payload.client_id,
        )

    @router.post("/v1/auth/workspace-token", status_code=200)
    async def mint_workspace_token(
        payload: WorkspaceTokenRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        tenant_svc: TenantService = request.app.state.tenant_service
        authz_svc: AuthzService = request.app.state.authz_service
        keyring: Ed25519Keyring = request.app.state.keyring

        ws_role = await tenant_svc.get_membership_role(
            session, workspace_id=payload.workspace_id, user_id=user_id
        )
        if not ws_role:
            raise ForbiddenError("Not a member of this workspace.")

        roles, perms = await authz_svc.resolve_subject_context(
            session, subject_id=user_id, workspace_id=payload.workspace_id
        )
        email = (
            await session.execute(select(UserModel.email).where(UserModel.id == user_id))
        ).scalar_one_or_none()
        target_aud = payload.client_id or keyring.issuer
        token = keyring.mint_access_token(
            sub=user_id,
            aud=target_aud,
            email=email,
            roles=roles,
            workspace_id=payload.workspace_id,
            ws_role=ws_role,
            perms=perms,
            expires_in_seconds=900,
        )
        return {
            "access_token": token,
            "token_type": "Bearer",
            "expires_in": 900,
            "ws_id": payload.workspace_id,
            "ws_role": ws_role,
            "perms": perms,
        }

    return router
