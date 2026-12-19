"""HTTP frontdoor router for password lifecycle and self-service account deletion."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from core.access_policy import ensure_password_auth_enabled
from identity.domain import UserProfileDTO
from identity.password_service import PasswordLifecycleService


class SetOrChangePasswordRequest(BaseModel):
    """Payload for POST /v1/users/me/password."""

    new_password: str
    current_password: str | None = None


class PasswordResetRequestBody(BaseModel):
    """Payload for POST /v1/auth/password-reset/request."""

    email: str


class PasswordResetConfirmBody(BaseModel):
    """Payload for POST /v1/auth/password-reset/confirm."""

    token: str
    new_password: str


class StatusResponse(BaseModel):
    """Simple status envelope for accepted/confirmed lifecycle operations."""

    status: str


def _resolve_password_service(request: Request) -> PasswordLifecycleService:
    svc = getattr(request.app.state, "password_service", None)
    if isinstance(svc, PasswordLifecycleService):
        return svc
    audit_svc = getattr(request.app.state, "audit_service", None)
    email_sender = getattr(request.app.state, "email_sender", None)
    return PasswordLifecycleService(
        audit_service=audit_svc,
        email_sender=email_sender,
    )


def create_identity_lifecycle_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for password lifecycle and account deletion."""
    router = APIRouter(tags=["identity"])

    @router.post(
        "/v1/users/me/password",
        response_model=UserProfileDTO,
        status_code=200,
    )
    async def set_or_change_password(
        request: Request,
        payload: SetOrChangePasswordRequest,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> UserProfileDTO:
        ensure_password_auth_enabled(request.app.state.settings)
        service = _resolve_password_service(request)
        profile = await service.set_or_change_password(
            session,
            user_id=user_id,
            new_password=payload.new_password,
            current_password=payload.current_password,
        )
        await session.commit()
        return profile

    @router.post(
        "/v1/auth/password-reset/request",
        response_model=StatusResponse,
        status_code=202,
    )
    async def request_password_reset(
        request: Request,
        payload: PasswordResetRequestBody,
        session: AsyncSession = Depends(get_session),
    ) -> StatusResponse:
        ensure_password_auth_enabled(request.app.state.settings)
        service = _resolve_password_service(request)
        await service.request_password_reset(session, email=payload.email)
        await session.commit()
        return StatusResponse(status="accepted")

    @router.post(
        "/v1/auth/password-reset/confirm",
        response_model=StatusResponse,
        status_code=200,
    )
    async def confirm_password_reset(
        request: Request,
        payload: PasswordResetConfirmBody,
        session: AsyncSession = Depends(get_session),
    ) -> StatusResponse:
        ensure_password_auth_enabled(request.app.state.settings)
        service = _resolve_password_service(request)
        await service.confirm_password_reset(
            session,
            token=payload.token,
            new_password=payload.new_password,
        )
        await session.commit()
        return StatusResponse(status="password_updated")

    @router.delete(
        "/v1/users/me",
        status_code=204,
    )
    async def delete_current_user(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        service = _resolve_password_service(request)
        await service.delete_user_account(session, user_id=user_id)
        await session.commit()
        return Response(status_code=204)

    return router
