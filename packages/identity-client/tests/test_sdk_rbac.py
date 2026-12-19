"""Offline RBAC claim verification tests for identity-client (TASK-0028)."""

from __future__ import annotations

import json
import time

import httpx
import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from identity_client import (
    IdentityClientConfig,
    JWTVerifier,
    Principal,
    create_principal_dependency,
    require_permission,
)


def test_offline_require_permission_enforces_exact_and_wildcard_claims() -> None:
    private_key = Ed25519PrivateKey.generate()
    jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": "k1", "use": "sig", "alg": "EdDSA"})

    def jwks_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"keys": [jwk]})

    config = IdentityClientConfig(issuer="https://auth.example.test", audience="movie-ranking-web")
    verifier = JWTVerifier(config, transport=httpx.MockTransport(jwks_handler))
    current_principal = create_principal_dependency(verifier)

    app = FastAPI()

    @app.get("/write")
    async def write_item(
        principal: Principal = Depends(require_permission("watchlist:write", principal_dep=current_principal)),
    ) -> dict[str, str | None]:
        return {"ws_id": principal.ws_id, "ws_role": principal.ws_role}

    @app.get("/delete")
    async def delete_item(
        principal: Principal = Depends(require_permission("watchlist:delete", principal_dep=current_principal)),
    ) -> dict[str, str | None]:
        return {"ws_id": principal.ws_id}

    now = int(time.time())
    curator_jwt = jwt.encode(
        {
            "iss": "https://auth.example.test",
            "sub": "u-elena",
            "aud": "movie-ranking-web",
            "iat": now,
            "exp": now + 300,
            "ws_id": "ws-123",
            "ws_role": "curator",
            "perms": ["watchlist:read", "watchlist:write"],
        },
        private_key,
        algorithm="EdDSA",
        headers={"kid": "k1"},
    )
    owner_jwt = jwt.encode(
        {
            "iss": "https://auth.example.test",
            "sub": "u-marcus",
            "aud": "movie-ranking-web",
            "iat": now,
            "exp": now + 300,
            "ws_id": "ws-123",
            "ws_role": "owner",
            "perms": ["*:*"],
        },
        private_key,
        algorithm="EdDSA",
        headers={"kid": "k1"},
    )

    with TestClient(app) as client:
        ok = client.get("/write", headers={"Authorization": f"Bearer {curator_jwt}"})
        assert ok.status_code == 200
        assert ok.json() == {"ws_id": "ws-123", "ws_role": "curator"}

        denied = client.get("/delete", headers={"Authorization": f"Bearer {curator_jwt}"})
        assert denied.status_code == 403

        wildcard_ok = client.get("/delete", headers={"Authorization": f"Bearer {owner_jwt}"})
        assert wildcard_ok.status_code == 200
