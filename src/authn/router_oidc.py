"""HTTP frontdoor router for OIDC client registry, /oauth/authorize, /oauth/token, and /oauth/userinfo."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from authn.cookies import PORTAL_SESSION_COOKIE
from authn.oidc_service import OidcService
from authn.ports import IdentityPort
from authn.session_service import SessionService
from core.errors import BadRequestError, UnauthorizedError


class RegisterClientRequest(BaseModel):
    """Payload for POST /v1/admin/clients."""

    client_id: str
    display_name: str
    redirect_uris: list[str]
    allowed_scopes: list[str] = Field(
        default_factory=lambda: ["openid", "profile", "email", "offline_access"]
    )
    allowed_auth_methods: list[str] | None = None
    logo_url: str | None = None
    accent_color: str | None = None
    is_public: bool = True


class UpdateClientRequest(BaseModel):
    """Payload for PATCH /v1/admin/clients/{client_id}."""

    display_name: str | None = None
    redirect_uris: list[str] | None = None
    allowed_scopes: list[str] | None = None
    allowed_auth_methods: list[str] | None = None
    logo_url: str | None = None
    accent_color: str | None = None
    is_public: bool | None = None


def _append_query_params(base_url: str, extra: dict[str, str]) -> str:
    parsed = urlparse(base_url)
    existing = dict(parse_qsl(parsed.query, keep_blank_values=True))
    existing.update(extra)
    return urlunparse(parsed._replace(query=urlencode(existing)))


async def _parse_token_payload(request: Request) -> dict[str, str]:
    content_type = request.headers.get("content-type", "").lower()
    if "x-www-form-urlencoded" in content_type or "multipart/form-data" in content_type:
        form = await request.form()
        return {str(k): str(v) for k, v in form.items()}
    try:
        body = await request.json()
    except Exception as exc:
        raise BadRequestError("Invalid token request payload.") from exc
    if not isinstance(body, dict):
        raise BadRequestError("Token payload must be an object.")
    return {str(k): str(v) for k, v in body.items() if v is not None}


def create_oidc_router(
    get_session: Callable[[Request], AsyncIterator[AsyncSession]],
    require_admin: Callable[..., Any],
    get_current_user_id: Callable[..., Any],
) -> APIRouter:
    """Construct the APIRouter for OIDC authorization, token exchange, and client registry."""
    router = APIRouter(tags=["oidc"])

    @router.post("/v1/admin/clients", status_code=201)
    async def register_client(
        request: Request,
        payload: RegisterClientRequest,
        _admin: Any = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        oidc_svc: OidcService = request.app.state.oidc_service
        created = await oidc_svc.register_client(
            session,
            client_id=payload.client_id,
            display_name=payload.display_name,
            redirect_uris=payload.redirect_uris,
            allowed_scopes=payload.allowed_scopes,
            allowed_auth_methods=payload.allowed_auth_methods,
            logo_url=payload.logo_url,
            accent_color=payload.accent_color,
            is_public=payload.is_public,
        )
        await session.commit()
        return created

    @router.get("/v1/admin/clients", status_code=200)
    async def list_clients(
        request: Request,
        _admin: Any = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        oidc_svc: OidcService = request.app.state.oidc_service
        items = await oidc_svc.list_clients(session)
        return {"items": items}

    @router.patch("/v1/admin/clients/{client_id}", status_code=200)
    async def update_client(
        client_id: str,
        request: Request,
        payload: UpdateClientRequest,
        _admin: Any = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        oidc_svc: OidcService = request.app.state.oidc_service
        fields = payload.model_fields_set
        kwargs: dict[str, Any] = {}
        for key in (
            "display_name",
            "redirect_uris",
            "allowed_scopes",
            "allowed_auth_methods",
            "logo_url",
            "accent_color",
            "is_public",
        ):
            if key in fields:
                kwargs[key] = getattr(payload, key)
        updated = await oidc_svc.update_client(session, client_id=client_id, **kwargs)
        await session.commit()
        return updated

    @router.delete("/v1/admin/clients/{client_id}", status_code=204)
    async def delete_client(
        client_id: str,
        request: Request,
        _admin: Any = Depends(require_admin),
        session: AsyncSession = Depends(get_session),
    ) -> Response:
        oidc_svc: OidcService = request.app.state.oidc_service
        await oidc_svc.delete_client(session, client_id=client_id)
        await session.commit()
        return Response(status_code=204)

    @router.get("/v1/oidc/clients/{client_id}", status_code=200)
    async def get_client_branding(
        client_id: str,
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        oidc_svc: OidcService = request.app.state.oidc_service
        return await oidc_svc.get_client_branding(session, client_id=client_id)

    @router.get("/oauth/authorize")
    async def authorize(
        request: Request,
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        response_type: str = Query("code"),
        scope: str = Query("openid profile email"),
        code_challenge: str | None = Query(None),
        code_challenge_method: str | None = Query(None),
        state: str | None = Query(None),
        nonce: str | None = Query(None),
        prompt: str | None = Query(None),
        idp_hint: str | None = Query(None),
        session: AsyncSession = Depends(get_session),
    ) -> RedirectResponse:
        oidc_svc: OidcService = request.app.state.oidc_service
        session_svc: SessionService = request.app.state.session_service
        client_row = await oidc_svc.validate_authorize_request(
            session,
            client_id=client_id,
            redirect_uri=redirect_uri,
            response_type=response_type,
            code_challenge=code_challenge,
            code_challenge_method=code_challenge_method,
            scope=scope,
        )
        client_allowed = set(
            json.loads(
                getattr(
                    client_row,
                    "allowed_auth_methods_json",
                    '["password", "google", "passkey"]',
                )
            )
        )

        raw_portal = request.cookies.get(PORTAL_SESSION_COOKIE)
        portal_session = (
            await session_svc.resolve_portal_session(session, raw_portal)
            if raw_portal
            else None
        )
        if portal_session is not None:
            identity_svc: IdentityPort = request.app.state.identity_service
            try:
                await identity_svc.get_user_profile(session, user_id=portal_session.user_id)
            except Exception as exc:
                await session_svc.revoke_portal_session(session, raw_portal or "")
                await session.commit()
                raise UnauthorizedError("Account is disabled.") from exc

        if portal_session is not None and prompt != "login":
            amr = json.loads(portal_session.amr_json)
            amr_methods = {
                "google" if m == "google" else "passkey" if m in ("hwk", "passkey") else "password"
                for m in amr
            }
            hint = (idp_hint or "").strip().lower()
            hint_ok = not hint or hint in amr_methods
            if (amr_methods & client_allowed) and hint_ok:
                assert code_challenge is not None
                code = await oidc_svc.issue_authorization_code(
                    session,
                    client_id=client_id,
                    user_id=portal_session.user_id,
                    redirect_uri=redirect_uri,
                    code_challenge=code_challenge,
                    scope=scope,
                    nonce=nonce,
                    amr=amr,
                )
                await session.commit()
                params: dict[str, str] = {"code": code}
                if state is not None:
                    params["state"] = state
                return RedirectResponse(url=_append_query_params(redirect_uri, params), status_code=302)

        if prompt == "none":
            err_params: dict[str, str] = {"error": "login_required"}
            if state is not None:
                err_params["state"] = state
            return RedirectResponse(
                url=_append_query_params(redirect_uri, err_params), status_code=302
            )

        settings = request.app.state.settings
        google_configured = bool(
            str(getattr(settings, "google_client_id", "")).strip()
            and str(getattr(settings, "google_client_secret", "")).strip()
        )
        hint_clean = (idp_hint or "").strip().lower()
        want_google_direct = hint_clean == "google" or client_allowed == {"google"}
        google_svc = getattr(request.app.state, "google_service", None)
        if (
            want_google_direct
            and google_configured
            and google_svc is not None
            and "error" not in request.query_params
            and code_challenge
        ):
            oidc_q: dict[str, str] = {
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "response_type": response_type,
                "code_challenge": code_challenge,
                "code_challenge_method": code_challenge_method or "S256",
                "scope": scope,
            }
            if state is not None:
                oidc_q["state"] = state
            if nonce is not None:
                oidc_q["nonce"] = nonce
            auth_url = await google_svc.start_login(session, redirect_uri=None, oidc_query=oidc_q)
            await session.commit()
            return RedirectResponse(url=auth_url, status_code=302)

        login_query = urlencode(list(request.query_params.multi_items()))
        return RedirectResponse(url=f"/login?{login_query}" if login_query else "/login", status_code=302)

    @router.post("/oauth/token", status_code=200)
    async def token_endpoint(
        request: Request,
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        params = await _parse_token_payload(request)
        grant_type = params.get("grant_type", "")
        oidc_svc: OidcService = request.app.state.oidc_service

        if grant_type == "authorization_code":
            result = await oidc_svc.exchange_authorization_code(
                session,
                client_id=params.get("client_id", ""),
                code=params.get("code", ""),
                redirect_uri=params.get("redirect_uri", ""),
                code_verifier=params.get("code_verifier", ""),
                user_agent=request.headers.get("user-agent"),
            )
            await session.commit()
            return result

        if grant_type == "refresh_token":
            result = await oidc_svc.exchange_refresh_token(
                session,
                client_id=params.get("client_id", ""),
                refresh_token=params.get("refresh_token", ""),
            )
            await session.commit()
            return result

        if grant_type == "client_credentials":
            sa_svc = getattr(request.app.state, "service_account_service", None)
            if sa_svc is None:
                raise BadRequestError("client_credentials grant is not configured.")
            raw_key = params.get("client_secret") or params.get("api_key") or ""
            return await sa_svc.exchange_api_key(
                session,
                raw_api_key=raw_key,
                requested_scope=params.get("scope"),
                requested_audience=params.get("audience") or params.get("client_id"),
            )

        raise BadRequestError("Unsupported grant_type.")

    @router.get("/oauth/userinfo", status_code=200)
    async def userinfo(
        request: Request,
        user_id: str = Depends(get_current_user_id),
        session: AsyncSession = Depends(get_session),
    ) -> dict[str, Any]:
        identity_svc: IdentityPort = request.app.state.identity_service
        profile = await identity_svc.get_user_profile(session, user_id=user_id)
        return {
            "sub": profile.id,
            "email": profile.email,
            "email_verified": profile.email_verified,
            "has_password": profile.has_password,
        }

    return router
