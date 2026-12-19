"""HTTP frontdoor router for M2M service accounts and rotatable API keys."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from authn.service_accounts import ServiceAccountService


class CreateServiceAccountRequest(BaseModel):
    name: str
    allowed_scopes: list[str]
    allowed_audiences: list[str] | None = None
    workspace_id: str | None = None


class CreateApiKeyRequest(BaseModel):
    label: str = "default"
    expires_in_days: int | None = Field(default=None, ge=1, le=3650)


class M2MTokenRequest(BaseModel):
    api_key: str
    scope: str | None = None
    audience: str | None = None


def create_m2m_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for /v1/service-accounts and /v1/auth/m2m/token."""
    router = APIRouter(tags=["m2m"])

    @router.post("/v1/service-accounts", status_code=201)
    async def create_sa(
        payload: CreateServiceAccountRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: ServiceAccountService = request.app.state.service_account_service
        created = await svc.create_service_account(
            session,
            actor_id=user_id,
            name=payload.name,
            allowed_scopes=payload.allowed_scopes,
            allowed_audiences=payload.allowed_audiences,
            workspace_id=payload.workspace_id,
        )
        await session.commit()
        return created

    @router.get("/v1/service-accounts", status_code=200)
    async def list_sas(
        request: Request,
        _user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: ServiceAccountService = request.app.state.service_account_service
        return {"items": await svc.list_service_accounts(session)}

    @router.post("/v1/service-accounts/{service_account_id}/api-keys", status_code=201)
    async def create_key(
        service_account_id: str,
        payload: CreateApiKeyRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: ServiceAccountService = request.app.state.service_account_service
        created = await svc.create_api_key(
            session,
            actor_id=user_id,
            service_account_id=service_account_id,
            label=payload.label,
            expires_in_days=payload.expires_in_days,
        )
        await session.commit()
        return created

    @router.get("/v1/service-accounts/{service_account_id}/api-keys", status_code=200)
    async def list_keys(
        service_account_id: str,
        request: Request,
        _user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: ServiceAccountService = request.app.state.service_account_service
        return {"items": await svc.list_api_keys(session, service_account_id=service_account_id)}

    @router.delete("/v1/service-accounts/{service_account_id}/api-keys/{key_id}", status_code=204)
    async def revoke_key(
        service_account_id: str,
        key_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        svc: ServiceAccountService = request.app.state.service_account_service
        await svc.revoke_api_key(
            session,
            actor_id=user_id,
            service_account_id=service_account_id,
            key_id=key_id,
        )
        await session.commit()
        return Response(status_code=204)

    @router.post("/v1/auth/m2m/token", status_code=200)
    async def exchange_m2m_token(
        payload: M2MTokenRequest,
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: ServiceAccountService = request.app.state.service_account_service
        return await svc.exchange_api_key(
            session,
            raw_api_key=payload.api_key,
            requested_scope=payload.scope,
            requested_audience=payload.audience,
        )

    return router
