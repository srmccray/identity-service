"""HTTP frontdoor router for global user registration, profile, and v1 migration."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from core.access_policy import ensure_email_allowed, ensure_password_auth_enabled
from identity.admin_service import (
    ensure_user_exists,
    list_admin_users,
    set_user_active_status,
)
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


class UpdateUserStatusRequest(BaseModel):
    """Payload for PATCH /v1/admin/users/{user_id}."""

    is_active: bool


class AdminUserListResponse(BaseModel):
    """Paginated admin listing of global user accounts (never exposes password hashes)."""

    items: list[UserProfileDTO]
    total: int
    limit: int
    offset: int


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
        "/v1/admin/users",
        response_model=AdminUserListResponse,
        dependencies=[Depends(require_admin)],
    )
    async def list_users_admin(
        search: str | None = Query(default=None),
        is_active: bool | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        session: AsyncSession = Depends(get_session),
    ) -> AdminUserListResponse:
        items, total = await list_admin_users(
            session,
            search=search,
            is_active=is_active,
            limit=limit,
            offset=offset,
        )
        return AdminUserListResponse(items=items, total=total, limit=limit, offset=offset)

    @router.patch(
        "/v1/admin/users/{user_id}",
        response_model=UserProfileDTO,
        dependencies=[Depends(require_admin)],
    )
    async def update_user_status_admin(
        user_id: str,
        request: Request,
        payload: UpdateUserStatusRequest,
        session: AsyncSession = Depends(get_session),
    ) -> UserProfileDTO:
        audit_svc = getattr(request.app.state, "audit_service", None)
        profile = await set_user_active_status(
            session,
            user_id=user_id,
            is_active=payload.is_active,
            audit_service=audit_svc,
        )
        if not payload.is_active:
            session_svc = getattr(request.app.state, "session_service", None)
            if session_svc is not None:
                await session_svc.revoke_all_user_sessions(session, user_id=user_id)
        await session.commit()
        return profile

    @router.post(
        "/v1/admin/users/{user_id}/revoke-sessions",
        dependencies=[Depends(require_admin)],
    )
    async def revoke_user_sessions_admin(
        user_id: str,
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        await ensure_user_exists(session, user_id=user_id)
        session_svc = getattr(request.app.state, "session_service", None)
        if session_svc is not None:
            await session_svc.revoke_all_user_sessions(session, user_id=user_id)
        audit_svc = getattr(request.app.state, "audit_service", None)
        if audit_svc is not None:
            await audit_svc.append_event(
                session,
                event_type="admin.user_sessions_revoked",
                subject_id=user_id,
                metadata={},
            )
        await session.commit()
        return {"user_id": user_id, "revoked": True}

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
