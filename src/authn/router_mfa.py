"""HTTP frontdoor router for RFC 6238 TOTP MFA enrollment, verification, and step-up."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authn.cookies import set_portal_cookies
from authn.keyring import Ed25519Keyring
from authn.mfa_service import MfaService
from authn.session_service import SessionService
from core.errors import BadRequestError
from identity.models import UserModel


class TotpCodeRequest(BaseModel):
    code: str
    mfa_challenge_token: str | None = None


def create_mfa_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for /v1/auth/mfa/* endpoints."""
    router = APIRouter(prefix="/v1/auth/mfa", tags=["mfa"])

    @router.get("/status", status_code=200)
    async def mfa_status(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: MfaService = request.app.state.mfa_service
        return await svc.get_status(session, user_id=user_id)

    @router.post("/totp/enroll", status_code=200)
    async def enroll_totp(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: MfaService = request.app.state.mfa_service
        email = (
            await session.execute(select(UserModel.email).where(UserModel.id == user_id))
        ).scalar_one()
        issuer = str(request.app.state.keyring.issuer)
        result = await svc.enroll_totp(
            session, user_id=user_id, email=email, issuer=issuer
        )
        await session.commit()
        return result

    @router.post("/totp/confirm", status_code=200)
    async def confirm_totp(
        payload: TotpCodeRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: MfaService = request.app.state.mfa_service
        result = await svc.confirm_totp(session, user_id=user_id, code=payload.code)
        await session.commit()
        return result

    @router.post("/totp/verify", status_code=200)
    async def verify_totp(
        payload: TotpCodeRequest,
        request: Request,
        response: Response,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: MfaService = request.app.state.mfa_service
        session_svc: SessionService = request.app.state.session_service
        keyring: Ed25519Keyring = request.app.state.keyring
        settings = request.app.state.settings

        if payload.mfa_challenge_token:
            uid, client_id, amr = await svc.consume_challenge_and_verify(
                session,
                challenge_token=payload.mfa_challenge_token,
                code=payload.code,
            )
            email = (
                await session.execute(select(UserModel.email).where(UserModel.id == uid))
            ).scalar_one()
            raw_portal, _portal = await session_svc.create_portal_session(
                session, user_id=uid, amr=tuple(amr)
            )
            raw_refresh, _fam = await session_svc.create_refresh_family(
                session,
                user_id=uid,
                client_id=client_id,
                user_agent=request.headers.get("user-agent"),
            )
            access_token = keyring.mint_access_token(
                sub=uid,
                aud=client_id,
                email=email,
                amr=tuple(amr),
                expires_in_seconds=900,
            )
            await session.commit()
            set_portal_cookies(
                response,
                session_token=raw_portal,
                secure=bool(getattr(settings, "cookie_secure", False)),
            )
            return {
                "verified": True,
                "access_token": access_token,
                "token_type": "Bearer",
                "expires_in": 900,
                "refresh_token": raw_refresh,
                "amr": amr,
            }

        user_id = await get_current_user_id(request, session)
        if not user_id:
            raise BadRequestError("mfa_challenge_token or authenticated session is required.")
        await svc.verify_code_or_recovery(session, user_id=user_id, code=payload.code)
        email = (
            await session.execute(select(UserModel.email).where(UserModel.id == user_id))
        ).scalar_one()
        access_token = keyring.mint_access_token(
            sub=user_id,
            aud=settings.issuer,
            email=email,
            amr=("pwd", "otp"),
            expires_in_seconds=900,
        )
        await session.commit()
        return {
            "verified": True,
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": 900,
            "amr": ["pwd", "otp"],
        }

    @router.delete("/totp", status_code=204)
    async def disable_totp(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        svc: MfaService = request.app.state.mfa_service
        await svc.disable_totp(session, user_id=user_id)
        await session.commit()
        return Response(status_code=204)

    return router
