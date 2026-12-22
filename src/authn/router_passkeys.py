"""HTTP frontdoor router for FIDO2/WebAuthn Passkeys."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from authn.cookies import set_portal_cookies
from authn.keyring import Ed25519Keyring
from authn.passkey_service import PasskeyService
from authn.session_service import SessionService
from identity.models import UserModel


class PasskeyRegisterVerifyRequest(BaseModel):
    challenge: str
    credential: dict[str, Any]
    label: str = "Passkey"


class PasskeyAuthVerifyRequest(BaseModel):
    challenge: str
    credential: dict[str, Any]
    client_id: str | None = None


def create_passkeys_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for /v1/auth/passkeys/* endpoints."""
    router = APIRouter(prefix="/v1/auth/passkeys", tags=["passkeys"])

    @router.get("", status_code=200)
    async def list_passkeys(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: PasskeyService = request.app.state.passkey_service
        return {"items": await svc.list_passkeys(session, user_id=user_id)}

    @router.delete("/{credential_row_id}", status_code=204)
    async def delete_passkey(
        credential_row_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        svc: PasskeyService = request.app.state.passkey_service
        await svc.delete_passkey(session, user_id=user_id, credential_row_id=credential_row_id)
        await session.commit()
        return Response(status_code=204)

    @router.post("/register/options", status_code=200)
    async def register_options(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: PasskeyService = request.app.state.passkey_service
        email = (
            await session.execute(select(UserModel.email).where(UserModel.id == user_id))
        ).scalar_one()
        options = await svc.begin_registration(session, user_id=user_id, email=email)
        await session.commit()
        return options

    @router.post("/register/verify", status_code=201)
    async def register_verify(
        payload: PasskeyRegisterVerifyRequest,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: PasskeyService = request.app.state.passkey_service
        created = await svc.finish_registration(
            session,
            user_id=user_id,
            challenge_b64=payload.challenge,
            credential=payload.credential,
            label=payload.label,
        )
        await session.commit()
        return created

    @router.post("/authenticate/options", status_code=200)
    async def auth_options(
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: PasskeyService = request.app.state.passkey_service
        options = await svc.begin_authentication(session)
        await session.commit()
        return options

    @router.post("/authenticate/verify", status_code=200)
    async def auth_verify(
        payload: PasskeyAuthVerifyRequest,
        request: Request,
        response: Response,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        svc: PasskeyService = request.app.state.passkey_service
        session_svc: SessionService = request.app.state.session_service
        keyring: Ed25519Keyring = request.app.state.keyring
        settings = request.app.state.settings
        oidc_svc = getattr(request.app.state, "oidc_service", None)
        if oidc_svc is not None and payload.client_id:
            await oidc_svc.ensure_client_allows_auth_method(
                session, client_id=payload.client_id, method="passkey"
            )

        uid = await svc.finish_authentication(
            session, challenge_b64=payload.challenge, credential=payload.credential
        )
        email = (
            await session.execute(select(UserModel.email).where(UserModel.id == uid))
        ).scalar_one()
        target_client = payload.client_id or settings.issuer
        raw_portal, _portal = await session_svc.create_portal_session(
            session, user_id=uid, amr=("hwk",)
        )
        raw_refresh, _fam = await session_svc.create_refresh_family(
            session,
            user_id=uid,
            client_id=target_client,
            user_agent=request.headers.get("user-agent"),
        )
        access_token = keyring.mint_access_token(
            sub=uid,
            aud=target_client,
            email=email,
            amr=("hwk",),
            expires_in_seconds=900,
        )
        await session.commit()
        set_portal_cookies(
            response,
            session_token=raw_portal,
            secure=bool(getattr(settings, "cookie_secure", False)),
        )
        return {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": 900,
            "refresh_token": raw_refresh,
            "amr": ["hwk"],
        }

    return router
