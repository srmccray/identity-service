"""Offline EdDSA (Ed25519) JWT verifier returning typed Principal objects."""

from __future__ import annotations

from typing import Any

import httpx
import jwt
from pydantic import ValidationError

from identity_client.jwks import JWKSClient
from identity_client.models import IdentityClientConfig, Principal, TokenVerificationError


def _extract_str_list(value: Any, *, field_name: str, allow_space_delimited: bool = False) -> list[str]:
    """Normalize a list or optional space-delimited claim into a list of non-empty strings."""
    if value is None:
        return []
    if isinstance(value, list):
        if not all(isinstance(item, str) for item in value):
            raise TokenVerificationError(f"Invalid '{field_name}' claim: expected list of strings")
        return [item for item in value if item]
    if allow_space_delimited and isinstance(value, str):
        return [part for part in value.split() if part]
    raise TokenVerificationError(f"Invalid '{field_name}' claim type")


class JWTVerifier:
    """Stateless verifier for EdDSA JWTs backed by a cached JWKSClient."""

    def __init__(
        self,
        config: IdentityClientConfig,
        jwks_client: JWKSClient | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        leeway_seconds: int = 0,
    ) -> None:
        self._config = config
        self._jwks_client = jwks_client or JWKSClient(config, transport=transport)
        self._leeway_seconds = leeway_seconds

    @property
    def jwks_client(self) -> JWKSClient:
        """Return the underlying JWKSClient."""
        return self._jwks_client

    async def verify_token(self, token: str) -> Principal:
        """Verify an EdDSA JWT header, signature, and claims and return a Principal."""
        if not isinstance(token, str) or not token.strip():
            raise TokenVerificationError("Missing bearer token")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise TokenVerificationError(f"Malformed JWT header: {exc}") from exc

        alg = header.get("alg")
        if alg != "EdDSA":
            raise TokenVerificationError(f"Unsupported JWT algorithm: {alg!r}")

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid.strip():
            raise TokenVerificationError("Missing or invalid 'kid' in JWT header")

        signing_key = await self._jwks_client.get_signing_key(kid)

        try:
            claims = jwt.decode(
                token,
                signing_key,
                algorithms=["EdDSA"],
                audience=self._config.audience,
                issuer=self._config.issuer,
                leeway=self._leeway_seconds,
                options={
                    "require": ["exp", "sub", "iss", "aud"],
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                    "verify_signature": True,
                },
            )
        except jwt.InvalidTokenError as exc:
            raise TokenVerificationError(f"Token verification failed: {exc}") from exc

        return self._claims_to_principal(claims)

    @staticmethod
    def _claims_to_principal(claims: dict[str, Any]) -> Principal:
        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise TokenVerificationError("Invalid 'sub' claim")

        raw_scopes = claims.get("scopes")
        if raw_scopes is None:
            scopes = _extract_str_list(claims.get("scope"), field_name="scope", allow_space_delimited=True)
        else:
            scopes = _extract_str_list(raw_scopes, field_name="scopes", allow_space_delimited=True)

        roles = _extract_str_list(claims.get("roles"), field_name="roles")
        amr = _extract_str_list(claims.get("amr"), field_name="amr")
        perms = _extract_str_list(claims.get("perms"), field_name="perms")
        ws_id = claims.get("ws_id") or claims.get("workspace_id")

        raw_exp = claims.get("exp")
        if not isinstance(raw_exp, (int, float)) or isinstance(raw_exp, bool):
            raise TokenVerificationError("Invalid 'exp' claim")

        try:
            return Principal(
                sub=sub,
                email=claims.get("email"),
                aud=claims["aud"],
                iss=claims["iss"],
                roles=roles,
                scopes=scopes,
                amr=amr,
                workspace_id=ws_id,
                ws_id=ws_id,
                ws_role=claims.get("ws_role"),
                perms=perms,
                jti=claims.get("jti"),
                exp=int(raw_exp),
            )
        except ValidationError as exc:
            raise TokenVerificationError(f"Invalid principal claims: {exc}") from exc
