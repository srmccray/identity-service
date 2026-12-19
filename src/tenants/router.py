"""HTTP frontdoor router for shared workspaces, memberships, and invitations."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from tenants.service import TenantService


class CreateWorkspaceRequest(BaseModel):
    name: str
    slug: str


class UpdateMemberRoleRequest(BaseModel):
    role: str


class CreateInvitationRequest(BaseModel):
    email: str
    role: str = "viewer"
    ttl_hours: int = Field(default=72, ge=1, le=720)


class AcceptInvitationRequest(BaseModel):
    token: str


def create_tenants_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for /v1/workspaces endpoints."""
    router = APIRouter(prefix="/v1/workspaces", tags=["workspaces"])

    @router.post("", status_code=201)
    async def create_workspace(
        payload: CreateWorkspaceRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        created = await svc.create_workspace(
            session, actor_id=user_id, name=payload.name, slug=payload.slug
        )
        await session.commit()
        return created

    @router.get("", status_code=200)
    async def list_workspaces(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        items = await svc.list_user_workspaces(session, user_id=user_id)
        return {"items": items}

    @router.post("/invitations/accept", status_code=200)
    async def accept_invitation(
        payload: AcceptInvitationRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        accepted = await svc.accept_invitation(
            session, actor_id=user_id, raw_token=payload.token
        )
        await session.commit()
        return accepted

    @router.get("/{workspace_id}/members", status_code=200)
    async def list_members(
        workspace_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        items = await svc.list_members(session, workspace_id=workspace_id, actor_id=user_id)
        return {"items": items}

    @router.patch("/{workspace_id}/members/{member_user_id}", status_code=200)
    async def update_member_role(
        workspace_id: str,
        member_user_id: str,
        payload: UpdateMemberRoleRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        updated = await svc.update_member_role(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            member_user_id=member_user_id,
            new_role=payload.role,
        )
        await session.commit()
        return updated

    @router.delete("/{workspace_id}/members/{member_user_id}", status_code=204)
    async def remove_member(
        workspace_id: str,
        member_user_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        svc: TenantService = request.app.state.tenant_service
        await svc.remove_member(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            member_user_id=member_user_id,
        )
        await session.commit()
        return Response(status_code=204)

    @router.post("/{workspace_id}/invitations", status_code=201)
    async def create_invitation(
        workspace_id: str,
        payload: CreateInvitationRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        issuer = str(request.app.state.keyring.issuer)
        created = await svc.create_invitation(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            email=payload.email,
            role=payload.role,
            ttl_hours=payload.ttl_hours,
            issuer=issuer,
        )
        await session.commit()
        return created

    @router.get("/{workspace_id}/invitations", status_code=200)
    async def list_invitations(
        workspace_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: TenantService = request.app.state.tenant_service
        items = await svc.list_invitations(session, workspace_id=workspace_id, actor_id=user_id)
        return {"items": items}

    @router.delete("/{workspace_id}/invitations/{invitation_id}", status_code=204)
    async def revoke_invitation(
        workspace_id: str,
        invitation_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        svc: TenantService = request.app.state.tenant_service
        await svc.revoke_invitation(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            invitation_id=invitation_id,
        )
        await session.commit()
        return Response(status_code=204)

    return router
