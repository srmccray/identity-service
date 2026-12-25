"""Minimal FastAPI relying-party reference app integrating identity-client 0.2.0."""

from __future__ import annotations

import base64
import hashlib
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from identity_client import (
    BFFConfig,
    IdentityClientConfig,
    JWKSClient,
    JWTVerifier,
    Principal,
    WebhookVerificationError,
    build_bff_router,
    create_principal_dependency,
    require_permission,
    verify_webhook_signature,
)


def generate_pkce_pair(verifier: str | None = None) -> tuple[str, str]:
    """Generate a RFC 7636 S256 (code_verifier, code_challenge) pair."""
    raw_verifier = verifier if verifier is not None else secrets.token_urlsafe(48)
    digest = hashlib.sha256(raw_verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return raw_verifier, challenge


def create_reference_app(
    *,
    issuer: str = "https://auth.stephenmccray.com",
    client_id: str = "movie-ranking-web",
    redirect_uri: str = "https://movies.stephenmccray.com/auth/callback",
    webhook_secret: str = "local-dev-webhook-secret",
    identity_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build a reference FastAPI relying-party app with zero local credential storage."""
    app = FastAPI(title="Reference Relying-Party App", version="0.2.0")

    cfg = IdentityClientConfig(issuer=issuer, audience=client_id)
    jwks_client = JWKSClient(cfg, transport=identity_transport)
    verifier = JWTVerifier(cfg, jwks_client=jwks_client)
    current_principal = create_principal_dependency(verifier)
    bff_cfg = BFFConfig(
        issuer=issuer,
        client_id=client_id,
        public_base_url=redirect_uri.removesuffix("/auth/callback"),
        state_signing_key="reference-app-state-key",
        cookie_secure=redirect_uri.startswith("https://"),
    )
    app.include_router(
        build_bff_router(bff_cfg, verifier, transport=identity_transport)
    )

    pending_states: dict[str, str] = {}
    deleted_user_ids: set[str] = set()
    movies: list[dict[str, Any]] = []

    app.state.pending_states = pending_states
    app.state.deleted_user_ids = deleted_user_ids
    app.state.movies = movies

    @app.get("/login")
    async def login(scope: str = "openid profile email offline_access") -> RedirectResponse:
        code_verifier, code_challenge = generate_pkce_pair()
        state = secrets.token_urlsafe(24)
        pending_states[state] = code_verifier
        params = urlencode(
            {
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "scope": scope,
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        return RedirectResponse(url=f"{issuer.rstrip('/')}/oauth/authorize?{params}", status_code=302)

    @app.get("/auth/callback")
    async def auth_callback(code: str, state: str) -> dict[str, Any]:
        code_verifier = pending_states.pop(state, None)
        if code_verifier is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Unknown or already consumed OIDC state.",
            )
        async with httpx.AsyncClient(
            transport=identity_transport,
            base_url=issuer.rstrip("/"),
            timeout=10.0,
        ) as client:
            resp = await client.post(
                "/oauth/token",
                data={
                    "grant_type": "authorization_code",
                    "client_id": client_id,
                    "code": code,
                    "redirect_uri": redirect_uri,
                    "code_verifier": code_verifier,
                },
            )
        if resp.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Token exchange failed: {resp.status_code}",
            )
        tokens = resp.json()
        principal = await verifier.verify_token(tokens["access_token"])
        return {
            "sub": principal.sub,
            "email": principal.email,
            "ws_id": principal.ws_id,
            "ws_role": principal.ws_role,
            "perms": principal.perms,
            "access_token": tokens["access_token"],
        }

    @app.get("/api/me")
    async def get_me(principal: Principal = Depends(current_principal)) -> dict[str, Any]:
        if principal.sub in deleted_user_ids:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User deleted.")
        return {
            "sub": principal.sub,
            "email": principal.email,
            "ws_id": principal.ws_id,
            "ws_role": principal.ws_role,
            "perms": principal.perms,
            "amr": principal.amr,
        }

    @app.post(
        "/api/movies",
        status_code=201,
        dependencies=[Depends(current_principal), Depends(require_permission("movies:write"))],
    )
    async def add_movie(request: Request, principal: Principal = Depends(current_principal)) -> dict[str, Any]:
        body = await request.json()
        entry = {"title": str(body.get("title", "")).strip(), "owner_id": principal.sub}
        movies.append(entry)
        return entry

    @app.post("/webhooks/identity", status_code=200)
    async def receive_webhook(request: Request) -> dict[str, Any]:
        raw_body = await request.body()
        sig = request.headers.get("X-Identity-Signature", "")
        try:
            event = verify_webhook_signature(webhook_secret, raw_body, sig)
        except WebhookVerificationError as exc:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
        if event.event_type == "user.deleted":
            user_id = str(event.data.get("user_id") or "")
            if user_id:
                deleted_user_ids.add(user_id)
        return {"received": event.event_type, "event_id": event.event_id}

    return app
