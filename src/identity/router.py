"""HTTP frontdoor router for global user registration, profile, and v1 migration."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from core.access_policy import ensure_email_allowed, ensure_password_auth_enabled
from identity.domain import UserProfileDTO, V1MigrationUserInput
from identity.service import IdentityService


class RegisterUserRequest(BaseModel):
    """Payload for POST /v1/users global account registration."""

    email: str
    password: str


class BulkMigrateUsersRequest(BaseModel):
    """Envelope payload for POST /v1/admin/migrations/users."""

    users: list[V1MigrationUserInput]


class V1MigrationResponse(BaseModel):
    """Summary counts returned by bulk v1 user migration."""

    imported: int
    skipped: int


def _resolve_service(request: Request) -> IdentityService:
    svc = getattr(request.app.state, "identity_service", None)
    if isinstance(svc, IdentityService):
        return svc
    audit_svc = getattr(request.app.state, "audit_service", None)
    return IdentityService(audit_service=audit_svc)


def create_identity_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    require_admin: Callable[..., Any],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the identity bounded-context APIRouter."""
    router = APIRouter(tags=["identity"])

    @router.post(
        "/v1/users",
        response_model=UserProfileDTO,
        status_code=201,
    )
    async def register_user(
        request: Request,
        payload: RegisterUserRequest,
        session: AsyncSession = Depends(get_session),
    ) -> UserProfileDTO:
        settings = request.app.state.settings
        ensure_password_auth_enabled(settings)
        ensure_email_allowed(payload.email, settings)
        service = _resolve_service(request)
        profile = await service.register_user(
            session,
            email=payload.email,
            password=payload.password,
        )
        await session.commit()
        return profile

    @router.post(
        "/v1/admin/migrations/users",
        response_model=V1MigrationResponse,
        dependencies=[Depends(require_admin)],
    )
    async def migrate_v1_users(
        request: Request,
        payload: BulkMigrateUsersRequest | list[V1MigrationUserInput],
        session: AsyncSession = Depends(get_session),
    ) -> V1MigrationResponse:
        items = payload.users if isinstance(payload, BulkMigrateUsersRequest) else payload
        service = _resolve_service(request)
        counts = await service.import_v1_users(session, items)
        await session.commit()
        return V1MigrationResponse(**counts)

    @router.get(
        "/v1/users/me",
        response_model=UserProfileDTO,
    )
    async def get_current_user_profile(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> UserProfileDTO:
        service = _resolve_service(request)
        return await service.get_user_profile(session, user_id=user_id)

    return router
