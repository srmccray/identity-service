"""HTTP frontdoor router for workspace upstream enterprise OIDC federation."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from authn.federation import FederationService


class ConfigureOidcProviderRequest(BaseModel):
    name: str
    issuer_url: str
    client_id: str
    client_secret: str
    default_role: str = "viewer"
    allowed_domains: list[str] | None = None


def create_federation_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for /v1/workspaces/{workspace_id}/federation/oidc."""
    router = APIRouter(prefix="/v1/workspaces/{workspace_id}/federation/oidc", tags=["federation"])

    @router.post("", status_code=201)
    async def configure_provider(
        workspace_id: str,
        payload: ConfigureOidcProviderRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: FederationService = request.app.state.federation_service
        created = await svc.configure_provider(
            session,
            workspace_id=workspace_id,
            actor_id=user_id,
            name=payload.name,
            issuer_url=payload.issuer_url,
            client_id=payload.client_id,
            client_secret=payload.client_secret,
            default_role=payload.default_role,
            allowed_domains=payload.allowed_domains,
        )
        await session.commit()
        return created

    @router.get("", status_code=200)
    async def list_providers(
        workspace_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: FederationService = request.app.state.federation_service
        items = await svc.list_providers(session, workspace_id=workspace_id, actor_id=user_id)
        return {"items": items}

    @router.get("/{provider_id}/login", status_code=200)
    async def start_federation_login(
        workspace_id: str,
        provider_id: str,
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: FederationService = request.app.state.federation_service
        data = await svc.start_login(session, workspace_id=workspace_id, provider_id=provider_id)
        await session.commit()
        return data

    @router.get("/{provider_id}/callback", status_code=200)
    async def federation_callback(
        workspace_id: str,
        provider_id: str,
        request: Request,
        code: str = Query(...),
        state: str = Query(...),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: FederationService = request.app.state.federation_service
        result = await svc.handle_callback(
            session,
            workspace_id=workspace_id,
            provider_id=provider_id,
            code=code,
            state=state,
        )
        await session.commit()
        return result

    return router
