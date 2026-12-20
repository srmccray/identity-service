"""Local-only mock upstream OIDC/Google IdP mounted at /_dev/upstream-idp (TASK-0073)."""

from __future__ import annotations

import secrets
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Form, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from authn.keyring import Ed25519Keyring
from core.errors import BadRequestError


def create_mock_idp_router() -> APIRouter:
    """Create the /_dev/upstream-idp router for offline Google & federation flows."""
    router = APIRouter(prefix="/_dev/upstream-idp", tags=["devkit"])
    codes: dict[str, dict[str, Any]] = {}

    def _idp_issuer(request: Request) -> str:
        base = str(request.app.state.keyring.issuer).rstrip("/")
        return f"{base}/_dev/upstream-idp"

    def _idp_keyring(request: Request) -> Ed25519Keyring:
        ring: Ed25519Keyring | None = getattr(request.app.state, "dev_mock_idp_keyring", None)
        if ring is None:
            ring = Ed25519Keyring.generate(issuer=_idp_issuer(request), kid="mock-idp-1")
            request.app.state.dev_mock_idp_keyring = ring
        return ring

    @router.get("/.well-known/openid-configuration")
    async def mock_discovery(request: Request) -> dict[str, Any]:
        iss = _idp_issuer(request)
        return {
            "issuer": iss,
            "authorization_endpoint": f"{iss}/authorize",
            "token_endpoint": f"{iss}/token",
            "jwks_uri": f"{iss}/.well-known/jwks.json",
            "response_types_supported": ["code"],
            "id_token_signing_alg_values_supported": ["EdDSA"],
        }

    @router.get("/.well-known/jwks.json")
    async def mock_jwks(request: Request) -> dict[str, Any]:
        return _idp_keyring(request).public_jwks()

    @router.get("/authorize")
    async def mock_authorize(
        client_id: str = Query(...),
        redirect_uri: str = Query(...),
        state: str = Query(default=""),
        nonce: str | None = Query(default=None),
        login_hint: str | None = Query(default=None),
        email: str | None = Query(default=None),
        sub: str | None = Query(default=None),
    ) -> RedirectResponse:
        resolved_email = (email or login_hint or "mock.user@example.com").strip().lower()
        resolved_sub = (sub or f"mock-sub-{resolved_email.split('@', 1)[0]}").strip()
        code = f"mock_code_{secrets.token_urlsafe(16)}"
        codes[code] = {
            "client_id": client_id,
            "nonce": nonce,
            "email": resolved_email,
            "sub": resolved_sub,
        }
        sep = "&" if "?" in redirect_uri else "?"
        qs = urlencode({"code": code, "state": state})
        return RedirectResponse(url=f"{redirect_uri}{sep}{qs}", status_code=302)

    @router.post("/token")
    async def mock_token(
        request: Request,
        code: str = Form(...),
        client_id: str = Form(...),
    ) -> JSONResponse:
        entry = codes.pop(code, None)
        if entry is None or entry["client_id"] != client_id:
            raise BadRequestError("Invalid or expired mock authorization code.")
        ring = _idp_keyring(request)
        id_token = ring.mint_id_token(
            sub=str(entry["sub"]),
            aud=client_id,
            email=str(entry["email"]),
            email_verified=True,
            nonce=entry["nonce"],
            amr=("mock",),
        )
        return JSONResponse(
            status_code=200,
            content={
                "id_token": id_token,
                "access_token": id_token,
                "token_type": "Bearer",
                "expires_in": 900,
            },
        )

    @router.get("/tokeninfo")
    async def mock_tokeninfo(
        request: Request,
        id_token: str = Query(...),
    ) -> dict[str, Any]:
        claims = _idp_keyring(request).verify_token(id_token)
        return {
            "sub": claims["sub"],
            "email": claims.get("email", ""),
            "email_verified": "true" if claims.get("email_verified", True) else "false",
            "aud": claims["aud"],
        }

    return router
