"""HTTP frontdoor router for Google social sign-in, browser-bound linking, and unlinking."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from authn.cookies import PORTAL_SESSION_COOKIE, set_portal_cookies
from authn.google_service import GoogleAuthService
from authn.session_service import SessionService
from core.errors import UnauthorizedError


def create_google_auth_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for Google OAuth sign-in, linking, and unlinking."""
    router = APIRouter(tags=["google-auth"])

    @router.get("/v1/auth/google/login")
    async def google_login(
        request: Request,
        redirect_uri: str | None = Query(None),
        client_id: str | None = Query(None),
        oidc_redirect_uri: str | None = Query(None),
        code_challenge: str | None = Query(None),
        code_challenge_method: str | None = Query(None),
        scope: str | None = Query(None),
        state: str | None = Query(None),
        nonce: str | None = Query(None),
        redirect: bool = Query(False),
        session: AsyncSession = Depends(get_session),
    ) -> Any:
        google_svc: GoogleAuthService = request.app.state.google_service
        oidc_query: dict[str, str] | None = None
        if client_id and oidc_redirect_uri and code_challenge:
            oidc_query = {
                "client_id": client_id,
                "redirect_uri": oidc_redirect_uri,
                "response_type": "code",
                "code_challenge": code_challenge,
                "code_challenge_method": code_challenge_method or "S256",
                "scope": scope or "openid profile email",
            }
            if state:
                oidc_query["state"] = state
            if nonce:
                oidc_query["nonce"] = nonce

        auth_url = await google_svc.start_login(
            session, redirect_uri=redirect_uri, oidc_query=oidc_query
        )
        await session.commit()
        if redirect:
            return RedirectResponse(url=auth_url, status_code=302)
        return {"authorization_url": auth_url}

    @router.get("/v1/auth/google/link")
    async def google_link(
        request: Request,
        redirect_uri: str | None = Query(None),
        redirect: bool = Query(False),
        session: AsyncSession = Depends(get_session),
    ) -> Any:
        raw_portal = request.cookies.get(PORTAL_SESSION_COOKIE)
        session_svc: SessionService = request.app.state.session_service
        portal_session = (
            await session_svc.resolve_portal_session(session, raw_portal)
            if raw_portal
            else None
        )
        if portal_session is None:
            raise UnauthorizedError("Active portal session cookie is required to link Google.")

        google_svc: GoogleAuthService = request.app.state.google_service
        auth_url = await google_svc.start_link(
            session,
            user_id=portal_session.user_id,
            portal_session_id=portal_session.id,
            redirect_uri=redirect_uri,
        )
        await session.commit()
        if redirect:
            return RedirectResponse(url=auth_url, status_code=302)
        return {"authorization_url": auth_url}

    @router.get("/v1/auth/google/callback")
    async def google_callback(
        request: Request,
        code: str | None = Query(None),
        state: str | None = Query(None),
        error: str | None = Query(None),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        raw_portal = request.cookies.get(PORTAL_SESSION_COOKIE)
        session_svc: SessionService = request.app.state.session_service
        current_portal = (
            await session_svc.resolve_portal_session(session, raw_portal)
            if raw_portal
            else None
        )
        google_svc: GoogleAuthService = request.app.state.google_service
        outcome = await google_svc.handle_callback(
            session,
            code=code,
            state=state,
            error=error,
            current_portal_session=current_portal,
        )
        await session.commit()

        secure_cookies = bool(getattr(request.app.state.settings, "cookie_secure", False))
        if outcome.redirect_url is not None:
            resp: Response = RedirectResponse(url=outcome.redirect_url, status_code=302)
        else:
            resp = JSONResponse(content=outcome.json_payload or {}, status_code=200)

        if outcome.portal_session_token is not None:
            set_portal_cookies(
                resp,
                session_token=outcome.portal_session_token,
                secure=secure_cookies,
            )
        return resp

    @router.delete("/v1/users/me/identities/{provider}", status_code=204)
    async def unlink_identity(
        provider: str,
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        google_svc: GoogleAuthService = request.app.state.google_service
        await google_svc.unlink_provider(session, user_id=user_id, provider=provider)
        await session.commit()
        return Response(status_code=204)

    return router
