"""Reusable FastAPI Stateless Cookie BFF router."""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from identity_client.bff_cookies import (
    BFFConfig,
    BFFUserResponse,
    PrincipalDep,
    PrincipalPolicy,
    check_principal_policy,
    clear_bff_session_cookies,
    create_bff_principal_dependency,
    problem_response,
    set_bff_session_cookies,
)
from identity_client.bff_session import (
    csrf_matches,
    decode_signed_state,
    encode_signed_state,
    generate_pkce_pair,
    sanitize_return_to,
)
from identity_client.models import Principal, TokenVerificationError
from identity_client.site_gate import KeyRingSource, mint_site_token
from identity_client.verifier import JWTVerifier

_NO_STORE = {"Cache-Control": "no-store"}


async def _exchange_token(
    config: BFFConfig,
    *,
    data: dict[str, str],
    transport: httpx.AsyncBaseTransport | None,
    http_client: httpx.AsyncClient | None,
) -> tuple[str, str] | None:
    if http_client is not None:
        resp = await http_client.post("/oauth/token", data=data)
    else:
        async with httpx.AsyncClient(
            base_url=config.issuer.rstrip("/"),
            transport=transport,
            timeout=10.0,
        ) as client:
            resp = await client.post("/oauth/token", data=data)
    if resp.status_code != 200:
        return None
    payload = resp.json()
    return str(payload.get("access_token", "")), str(payload.get("refresh_token", ""))


def build_bff_router(
    config: BFFConfig,
    verifier: JWTVerifier,
    *,
    principal_dep: PrincipalDep | None = None,
    site_key_ring: KeyRingSource | None = None,
    principal_policy: PrincipalPolicy | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    http_client: httpx.AsyncClient | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> APIRouter:
    """Build the Stateless Cookie BFF router (``/login``, ``/callback``, ``/resume``, ``/refresh``, ``/logout``, ``/me``)."""
    if config.site_cookie_name and site_key_ring is None:
        raise ValueError("site_key_ring is required when config.site_cookie_name is set")

    resolved_dep = principal_dep or create_bff_principal_dependency(
        config,
        verifier,
        principal_policy=principal_policy,
    )
    router = APIRouter(prefix=config.auth_prefix, tags=["auth"])

    def _start_session(response: Response, access: str, refresh: str | None) -> None:
        site_token: str | None = None
        if config.site_cookie_name and site_key_ring is not None:
            site_token = mint_site_token(
                site_key_ring(),
                int(clock().timestamp()),
                ttl_seconds=config.site_cookie_ttl_seconds,
            )
        set_bff_session_cookies(
            response,
            config,
            access_token=access,
            refresh_token=refresh,
            site_token=site_token,
        )

    async def _verify_or_reject(
        request: Request,
        access: str,
        *,
        clear_on_fail: bool,
    ) -> Principal | JSONResponse:
        try:
            principal = await verifier.verify_token(access)
        except TokenVerificationError as exc:
            resp = problem_response(401, "Unauthorized", f"Invalid access token: {exc}", request.url.path)
            if clear_on_fail:
                clear_bff_session_cookies(resp, config)
            return resp
        denial = check_principal_policy(principal, config, principal_policy)
        if denial is not None:
            resp = problem_response(403, "Forbidden", denial, request.url.path)
            clear_bff_session_cookies(resp, config)
            return resp
        return principal

    @router.get("/login")
    async def login(return_to: str = Query(default="/")) -> RedirectResponse:
        verifier_code, challenge = generate_pkce_pair()
        state = secrets.token_urlsafe(24)
        signed = encode_signed_state(
            config.state_signing_key,
            state=state,
            code_verifier=verifier_code,
            return_to=return_to,
            now_ts=int(time.time()),
            ttl_seconds=config.state_ttl_seconds,
        )
        query: dict[str, str] = {
            "response_type": "code",
            "client_id": config.client_id,
            "redirect_uri": config.callback_uri,
            "scope": config.scopes,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        if config.idp_hint:
            query["idp_hint"] = config.idp_hint
        target = f"{config.issuer.rstrip('/')}/oauth/authorize?{urlencode(query)}"
        resp = RedirectResponse(target, status_code=status.HTTP_302_FOUND)
        resp.set_cookie(
            config.resolved_state_cookie_name,
            signed,
            max_age=config.state_ttl_seconds,
            httponly=True,
            secure=config.cookie_secure,
            samesite="lax",
            path=config.auth_prefix,
        )
        return resp

    @router.get("/callback")
    async def callback(request: Request, code: str, state: str) -> Response:
        raw_state = request.cookies.get(config.resolved_state_cookie_name, "")
        if not raw_state:
            return problem_response(401, "Unauthorized", "Missing OIDC state cookie.", request.url.path)
        try:
            data = decode_signed_state(config.state_signing_key, raw_state, now_ts=int(time.time()))
        except ValueError as exc:
            return problem_response(401, "Unauthorized", str(exc), request.url.path)
        if not secrets.compare_digest(data["state"], state):
            return problem_response(401, "Unauthorized", "OIDC state mismatch.", request.url.path)

        tokens = await _exchange_token(
            config,
            data={
                "grant_type": "authorization_code",
                "client_id": config.client_id,
                "code": code,
                "redirect_uri": config.callback_uri,
                "code_verifier": data["code_verifier"],
            },
            transport=transport,
            http_client=http_client,
        )
        if tokens is None:
            return problem_response(401, "Unauthorized", "Identity token exchange failed.", request.url.path)
        access, refresh = tokens
        verified = await _verify_or_reject(request, access, clear_on_fail=False)
        if isinstance(verified, JSONResponse):
            return verified

        resp = RedirectResponse(data["return_to"], status_code=status.HTTP_302_FOUND)
        resp.delete_cookie(
            config.resolved_state_cookie_name,
            path=config.auth_prefix,
            secure=config.cookie_secure,
        )
        _start_session(resp, access, refresh or None)
        return resp

    @router.get("/resume")
    async def resume(request: Request, return_to: str = Query(default="/")) -> Response:
        target = sanitize_return_to(return_to)
        token = request.cookies.get(config.resolved_refresh_cookie_name, "")
        if token:
            tokens = await _exchange_token(
                config,
                data={
                    "grant_type": "refresh_token",
                    "client_id": config.client_id,
                    "refresh_token": token,
                },
                transport=transport,
                http_client=http_client,
            )
            if tokens is not None:
                access, rotated = tokens
                verified = await _verify_or_reject(request, access, clear_on_fail=True)
                if isinstance(verified, JSONResponse):
                    if verified.status_code == status.HTTP_403_FORBIDDEN:
                        return verified
                else:
                    resp = RedirectResponse(target, status_code=status.HTTP_302_FOUND, headers=_NO_STORE)
                    _start_session(resp, access, rotated or None)
                    return resp

        login_url = f"{config.auth_prefix}/login?{urlencode({'return_to': target})}"
        resp = RedirectResponse(login_url, status_code=status.HTTP_302_FOUND, headers=_NO_STORE)
        clear_bff_session_cookies(resp, config)
        return resp

    @router.post("/refresh", status_code=status.HTTP_204_NO_CONTENT)
    async def refresh(request: Request) -> Response:
        if not csrf_matches(
            request.cookies.get(config.csrf_cookie_name),
            request.headers.get(config.csrf_header_name),
        ):
            return problem_response(403, "Forbidden", "CSRF token missing or invalid.", request.url.path)

        token = request.cookies.get(config.resolved_refresh_cookie_name, "")
        if not token:
            return problem_response(401, "Unauthorized", "Missing refresh cookie.", request.url.path)

        tokens = await _exchange_token(
            config,
            data={
                "grant_type": "refresh_token",
                "client_id": config.client_id,
                "refresh_token": token,
            },
            transport=transport,
            http_client=http_client,
        )
        if tokens is None:
            resp = problem_response(401, "Unauthorized", "Refresh session rejected.", request.url.path)
            clear_bff_session_cookies(resp, config)
            return resp

        access, rotated = tokens
        verified = await _verify_or_reject(request, access, clear_on_fail=True)
        if isinstance(verified, JSONResponse):
            return verified

        ok_resp = Response(status_code=status.HTTP_204_NO_CONTENT)
        _start_session(ok_resp, access, rotated or None)
        return ok_resp

    @router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
    async def logout(request: Request) -> Response:
        if not csrf_matches(
            request.cookies.get(config.csrf_cookie_name),
            request.headers.get(config.csrf_header_name),
        ):
            return problem_response(403, "Forbidden", "CSRF token missing or invalid.", request.url.path)
        resp = Response(status_code=status.HTTP_204_NO_CONTENT)
        clear_bff_session_cookies(resp, config)
        return resp

    @router.get("/me", response_model=BFFUserResponse)
    async def me(principal: Principal = Depends(resolved_dep)) -> BFFUserResponse:
        return BFFUserResponse(
            sub=principal.sub,
            email=principal.email,
            roles=principal.roles,
            ws_id=principal.ws_id,
            ws_role=principal.ws_role,
            perms=principal.perms,
        )

    return router


__all__ = [
    "BFFConfig",
    "BFFUserResponse",
    "PrincipalDep",
    "PrincipalPolicy",
    "build_bff_router",
    "clear_bff_session_cookies",
    "create_bff_principal_dependency",
    "set_bff_session_cookies",
]
