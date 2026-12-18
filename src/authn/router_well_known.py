"""HTTP frontdoor router for edge-cached OIDC Discovery and Ed25519 JWKS endpoints."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from authn.keyring import Ed25519Keyring

WELL_KNOWN_CACHE_CONTROL = "public, max-age=300, stale-while-revalidate=3600"


class JWKPublicKey(BaseModel):
    """RFC 8037 OKP Ed25519 public JWK entry (strictly excludes private material)."""

    kty: Literal["OKP"]
    crv: Literal["Ed25519"]
    x: str
    kid: str
    use: Literal["sig"]
    alg: Literal["EdDSA"]


class JWKSResponse(BaseModel):
    """JWKS document returned by GET /.well-known/jwks.json."""

    keys: list[JWKPublicKey]


class OIDCDiscoveryMetadata(BaseModel):
    """RFC 8414 / OpenID Connect Discovery 1.0 metadata document."""

    issuer: str
    authorization_endpoint: str
    token_endpoint: str
    userinfo_endpoint: str
    jwks_uri: str
    response_types_supported: list[str]
    subject_types_supported: list[str]
    id_token_signing_alg_values_supported: list[str]
    code_challenge_methods_supported: list[str]
    grant_types_supported: list[str]
    token_endpoint_auth_methods_supported: list[str]
    scopes_supported: list[str]


def create_well_known_router(
    get_keyring: Callable[[Request], Ed25519Keyring],
    get_issuer: Callable[[Request], str],
) -> APIRouter:
    """Construct the edge-cacheable /.well-known discovery and JWKS APIRouter."""
    router = APIRouter(tags=["oidc-discovery"])

    @router.get(
        "/.well-known/openid-configuration",
        response_model=OIDCDiscoveryMetadata,
    )
    async def openid_configuration(
        response: Response,
        issuer: str = Depends(get_issuer),
    ) -> OIDCDiscoveryMetadata:
        response.headers["Cache-Control"] = WELL_KNOWN_CACHE_CONTROL
        base = issuer.rstrip("/")
        return OIDCDiscoveryMetadata(
            issuer=issuer,
            authorization_endpoint=f"{base}/oauth/authorize",
            token_endpoint=f"{base}/oauth/token",
            userinfo_endpoint=f"{base}/oauth/userinfo",
            jwks_uri=f"{base}/.well-known/jwks.json",
            response_types_supported=["code"],
            subject_types_supported=["public"],
            id_token_signing_alg_values_supported=["EdDSA"],
            code_challenge_methods_supported=["S256"],
            grant_types_supported=["authorization_code", "refresh_token"],
            token_endpoint_auth_methods_supported=["none", "client_secret_post"],
            scopes_supported=["openid", "profile", "email", "offline_access"],
        )

    @router.get(
        "/.well-known/jwks.json",
        response_model=JWKSResponse,
    )
    async def jwks_document(
        response: Response,
        keyring: Ed25519Keyring = Depends(get_keyring),
    ) -> JWKSResponse:
        response.headers["Cache-Control"] = WELL_KNOWN_CACHE_CONTROL
        return JWKSResponse.model_validate(keyring.public_jwks())

    return router
