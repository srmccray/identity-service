"""HTTP frontdoor router for password login, logout, and active session management."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from authn.cookies import PORTAL_SESSION_COOKIE, clear_portal_cookies, set_portal_cookies
from authn.keyring import Ed25519Keyring
from authn.ports import IdentityPort
from authn.session_service import SessionService
from core.access_policy import ensure_email_allowed, ensure_password_auth_enabled
from core.errors import BadRequestError


class SessionListResponse(BaseModel):
    """Wrapper response listing active user sessions."""

    items: list[dict[str, Any]]


class RevokeOthersResponse(BaseModel):
    """Summary count of revoked sibling sessions."""

    revoked_count: int


async def _parse_login_credentials(request: Request) -> tuple[str, str, str | None]:
    content_type = request.headers.get("content-type", "").lower()
    if "x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        email = str(form.get("email") or form.get("username") or "").strip()
        password = str(form.get("password") or "")
        client_id = str(form.get("client_id")).strip() if form.get("client_id") else None
        return email, password, client_id

    try:
        body = await request.json()
    except Exception as exc:
        raise BadRequestError("Invalid login request payload.") from exc
    if not isinstance(body, dict):
        raise BadRequestError("Login payload must be a JSON object.")
    email = str(body.get("email") or body.get("username") or "").strip()
    password = str(body.get("password") or "")
    raw_cid = body.get("client_id")
    client_id = str(raw_cid).strip() if isinstance(raw_cid, str) and raw_cid.strip() else None
    return email, password, client_id


def create_auth_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for login, logout, and session management."""
    router = APIRouter(tags=["auth"])

    @router.get("/v1/auth/config", status_code=200)
    async def get_auth_config(request: Request) -> dict[str, bool]:
        settings = request.app.state.settings
        return {
            "password_auth_enabled": bool(getattr(settings, "allow_password_auth", True)),
            "google_auth_enabled": bool(str(getattr(settings, "google_client_id", "")).strip()),
        }

    @router.post("/v1/auth/login", status_code=200)
    async def login(
        request: Request,
        response: Response,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        settings = request.app.state.settings
        ensure_password_auth_enabled(settings)

        email, password, client_id = await _parse_login_credentials(request)
        if not email or not password:
            raise BadRequestError("Email and password are required.")
        ensure_email_allowed(email, settings)
        oidc_svc = getattr(request.app.state, "oidc_service", None)
        if oidc_svc is not None and client_id:
            await oidc_svc.ensure_client_allows_auth_method(
                session, client_id=client_id, method="password"
            )

        identity_svc: IdentityPort = request.app.state.identity_service
        session_svc: SessionService = request.app.state.session_service
        keyring: Ed25519Keyring = request.app.state.keyring

        profile = await identity_svc.authenticate_password(
            session, email=email, password=password
        )
        target_client = client_id or settings.issuer
        mfa_svc = getattr(request.app.state, "mfa_service", None)
        if mfa_svc is not None and await mfa_svc.has_confirmed_totp(session, user_id=profile.id):
            challenge_token = await mfa_svc.create_mfa_challenge(
                session, user_id=profile.id, client_id=target_client, amr=("pwd",)
            )
            await session.commit()
            return {
                "mfa_required": True,
                "mfa_challenge_token": challenge_token,
                "methods": ["totp"],
            }

        raw_portal_token, _portal = await session_svc.create_portal_session(
            session, user_id=profile.id, amr=("pwd",)
        )
        raw_refresh, _family = await session_svc.create_refresh_family(
            session,
            user_id=profile.id,
            client_id=target_client,
            user_agent=request.headers.get("user-agent"),
        )
        access_token = keyring.mint_access_token(
            sub=profile.id,
            aud=target_client,
            email=profile.email,
            amr=("pwd",),
            expires_in_seconds=900,
        )
        await session.commit()

        set_portal_cookies(
            response,
            session_token=raw_portal_token,
            secure=bool(getattr(settings, "cookie_secure", False)),
        )
        return {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": 900,
            "refresh_token": raw_refresh,
            "user": {
                "id": profile.id,
                "email": profile.email,
                "email_verified": profile.email_verified,
                "has_password": profile.has_password,
            },
        }

    @router.post("/v1/auth/logout", status_code=204)
    async def logout(
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        settings = request.app.state.settings
        session_svc: SessionService = request.app.state.session_service
        raw_portal = request.cookies.get(PORTAL_SESSION_COOKIE)
        if raw_portal:
            await session_svc.revoke_portal_session(session, raw_portal)
            await session.commit()
        resp = Response(status_code=204)
        clear_portal_cookies(resp, secure=bool(getattr(settings, "cookie_secure", False)))
        return resp

    @router.get("/v1/users/me/sessions", response_model=SessionListResponse, status_code=200)
    async def list_sessions(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> SessionListResponse:
        session_svc: SessionService = request.app.state.session_service
        items = await session_svc.list_user_sessions(session, user_id=user_id)
        return SessionListResponse(items=items)

    @router.delete("/v1/users/me/sessions/{session_id}", status_code=204)
    async def revoke_session(
        session_id: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        session_svc: SessionService = request.app.state.session_service
        await session_svc.revoke_session_family(session, user_id=user_id, family_id=session_id)
        await session.commit()
        return Response(status_code=204)

    @router.post(
        "/v1/users/me/sessions/revoke-others",
        response_model=RevokeOthersResponse,
        status_code=200,
    )
    async def revoke_other_sessions(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> RevokeOthersResponse:
        session_svc: SessionService = request.app.state.session_service
        keep_portal_id = getattr(request.state, "portal_session_id", None)
        revoked_count = await session_svc.revoke_other_sessions(
            session,
            user_id=user_id,
            keep_portal_session_id=keep_portal_id,
        )
        await session.commit()
        return RevokeOthersResponse(revoked_count=revoked_count)

    return router
