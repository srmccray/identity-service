"""Ed25519 (EdDSA) signing keyring, JWT minter/verifier, and RFC 8037 JWKS serializer."""

from __future__ import annotations

import json
import secrets
import time
import uuid
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

from core.errors import UnauthorizedError, ValidationDomainError

if TYPE_CHECKING:
    from core.config import Settings

_DEFAULT_ISSUER = "https://auth.stephenmccray.com"


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationDomainError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _validate_audience(aud: str | list[str]) -> str | list[str]:
    if isinstance(aud, str):
        return _require_non_empty_str(aud, "aud")
    if isinstance(aud, list) and aud and all(isinstance(item, str) and item.strip() for item in aud):
        return [item.strip() for item in aud]
    raise ValidationDomainError("aud must be a non-empty string or non-empty list of strings.")


def _load_ed25519_private_key(pem_data: str) -> Ed25519PrivateKey:
    if not isinstance(pem_data, str) or not pem_data.strip():
        raise ValidationDomainError("Ed25519 private key PEM must be a non-empty string.")
    try:
        key = load_pem_private_key(pem_data.encode("utf-8"), password=None)
    except Exception as exc:
        raise ValidationDomainError(f"Invalid Ed25519 PEM private key: {exc}") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise ValidationDomainError("Signing key must be an Ed25519 private key.")
    return key


def _public_key_to_jwk(kid: str, private_key: Ed25519PrivateKey) -> dict[str, Any]:
    raw_jwk = json.loads(jwt.algorithms.OKPAlgorithm.to_jwk(private_key.public_key()))
    raw_jwk.pop("d", None)
    return {
        "kty": "OKP",
        "crv": "Ed25519",
        "x": str(raw_jwk["x"]),
        "kid": kid,
        "use": "sig",
        "alg": "EdDSA",
    }


def _parse_signing_keys_payload(raw_json: str) -> tuple[str, dict[str, Ed25519PrivateKey]]:
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise ValidationDomainError(f"Invalid ed25519_signing_keys_json: {exc}") from exc

    if isinstance(parsed, dict):
        active_kid = _require_non_empty_str(parsed.get("active_kid"), "active_kid")
        raw_keys = parsed.get("keys")
        if not isinstance(raw_keys, dict) or not raw_keys:
            raise ValidationDomainError("keys mapping must be a non-empty object.")
        keys = {
            _require_non_empty_str(kid, "kid"): _load_ed25519_private_key(pem)
            for kid, pem in raw_keys.items()
        }
        if active_kid not in keys:
            raise ValidationDomainError(f"active_kid {active_kid!r} not found in keys.")
        return active_kid, keys

    if isinstance(parsed, list) and parsed:
        keys_map: dict[str, Ed25519PrivateKey] = {}
        active_kids: list[str] = []
        for entry in parsed:
            if not isinstance(entry, dict):
                raise ValidationDomainError("Each key entry must be an object.")
            kid = _require_non_empty_str(entry.get("kid"), "kid")
            if kid in keys_map:
                raise ValidationDomainError(f"Duplicate kid {kid!r} in signing keys.")
            pem = entry.get("private_key_pem")
            keys_map[kid] = _load_ed25519_private_key(pem if isinstance(pem, str) else "")
            if bool(entry.get("active", False)):
                active_kids.append(kid)
        if len(active_kids) != 1:
            raise ValidationDomainError("Signing key list must designate exactly one active key.")
        return active_kids[0], keys_map

    raise ValidationDomainError(
        "ed25519_signing_keys_json must be a key-map object or non-empty key list."
    )


class Ed25519Keyring:
    """In-memory Ed25519 (EdDSA) keyring supporting active signing and retiring verification keys."""

    def __init__(
        self,
        *,
        issuer: str,
        active_kid: str,
        keys: Mapping[str, Ed25519PrivateKey],
    ) -> None:
        self._issuer = _require_non_empty_str(issuer, "issuer")
        resolved_active = _require_non_empty_str(active_kid, "active_kid")
        if not keys:
            raise ValidationDomainError("Keyring requires at least one Ed25519 private key.")

        validated_keys: dict[str, Ed25519PrivateKey] = {}
        for kid, private_key in keys.items():
            clean_kid = _require_non_empty_str(kid, "kid")
            if not isinstance(private_key, Ed25519PrivateKey):
                raise ValidationDomainError(f"Key {clean_kid!r} must be an Ed25519PrivateKey.")
            validated_keys[clean_kid] = private_key

        if resolved_active not in validated_keys:
            raise ValidationDomainError(f"active_kid {resolved_active!r} is missing from keys.")

        self._active_kid = resolved_active
        self._keys = validated_keys

    @classmethod
    def from_private_keys(
        cls,
        active_kid: str,
        keys: Mapping[str, Ed25519PrivateKey],
        issuer: str = _DEFAULT_ISSUER,
    ) -> Ed25519Keyring:
        """Build a keyring from programmatic Ed25519PrivateKey instances."""
        return cls(issuer=issuer, active_kid=active_kid, keys=keys)

    @classmethod
    def from_json(cls, raw_json: str, *, issuer: str = _DEFAULT_ISSUER) -> Ed25519Keyring:
        """Build a keyring from a JSON configuration string."""
        active_kid, keys = _parse_signing_keys_payload(raw_json)
        return cls(issuer=issuer, active_kid=active_kid, keys=keys)

    @classmethod
    def generate(
        cls,
        *,
        issuer: str = _DEFAULT_ISSUER,
        kid: str | None = None,
    ) -> Ed25519Keyring:
        """Generate a fresh ephemeral Ed25519 keyring for dev/test usage."""
        resolved_kid = (
            _require_non_empty_str(kid, "kid")
            if kid is not None
            else f"ephemeral-{secrets.token_hex(8)}"
        )
        return cls(
            issuer=issuer,
            active_kid=resolved_kid,
            keys={resolved_kid: Ed25519PrivateKey.generate()},
        )

    @classmethod
    def from_settings(cls, settings: Settings) -> Ed25519Keyring:
        """Load signing keys from Settings or generate an ephemeral keypair if unconfigured."""
        raw_json = settings.ed25519_signing_keys_json.strip()
        if not raw_json:
            return cls.generate(issuer=settings.issuer)
        return cls.from_json(raw_json, issuer=settings.issuer)

    @property
    def issuer(self) -> str:
        """Return the issuer identifier embedded into and verified on tokens."""
        return self._issuer

    @property
    def active_kid(self) -> str:
        """Return the currently active signing key ID."""
        return self._active_kid

    @property
    def retiring_kids(self) -> tuple[str, ...]:
        """Return key IDs retained solely for overlapping signature verification."""
        return tuple(kid for kid in self._keys if kid != self._active_kid)

    def rotate_key(
        self,
        new_kid: str,
        new_private_key: Ed25519PrivateKey | None = None,
    ) -> str:
        """Activate a new signing key while retaining previous keys as retiring verifiers."""
        clean_kid = _require_non_empty_str(new_kid, "new_kid")
        if clean_kid in self._keys:
            raise ValidationDomainError(f"Key ID {clean_kid!r} already exists in keyring.")
        resolved_key = (
            new_private_key if new_private_key is not None else Ed25519PrivateKey.generate()
        )
        if not isinstance(resolved_key, Ed25519PrivateKey):
            raise ValidationDomainError("new_private_key must be an Ed25519PrivateKey.")
        self._keys[clean_kid] = resolved_key
        self._active_kid = clean_kid
        return clean_kid

    def public_jwks(self) -> dict[str, Any]:
        """Export active and retiring public keys as an RFC 8037 OKP JWKS dictionary."""
        ordered_kids = [self._active_kid, *self.retiring_kids]
        return {
            "keys": [_public_key_to_jwk(kid, self._keys[kid]) for kid in ordered_kids]
        }

    def mint_access_token(
        self,
        *,
        sub: str,
        aud: str | list[str],
        email: str | None = None,
        roles: Sequence[str] = (),
        scopes: Sequence[str] = (),
        amr: Sequence[str] = (),
        workspace_id: str | None = None,
        ws_role: str | None = None,
        perms: Sequence[str] = (),
        expires_in_seconds: int = 900,
        jti: str | None = None,
    ) -> str:
        """Mint an EdDSA-signed access token using the active signing key."""
        clean_sub = _require_non_empty_str(sub, "sub")
        clean_aud = _validate_audience(aud)
        resolved_jti = (
            _require_non_empty_str(jti, "jti") if jti is not None else str(uuid.uuid4())
        )
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": self._issuer,
            "sub": clean_sub,
            "aud": clean_aud,
            "iat": now,
            "exp": now + int(expires_in_seconds),
            "jti": resolved_jti,
            "roles": list(roles),
            "scope": " ".join(str(item) for item in scopes if item),
            "amr": list(amr),
        }
        if email is not None:
            payload["email"] = email
        if workspace_id is not None:
            payload["workspace_id"] = workspace_id
            payload["ws_id"] = workspace_id
        if ws_role is not None:
            payload["ws_role"] = ws_role
        if perms:
            payload["perms"] = sorted({str(p).strip().lower() for p in perms if str(p).strip()})
        return jwt.encode(
            payload,
            self._keys[self._active_kid],
            algorithm="EdDSA",
            headers={"kid": self._active_kid},
        )

    def mint_id_token(
        self,
        *,
        sub: str,
        aud: str,
        email: str | None = None,
        email_verified: bool | None = None,
        nonce: str | None = None,
        amr: Sequence[str] = (),
        expires_in_seconds: int = 900,
    ) -> str:
        """Mint an EdDSA-signed OIDC ID token using the active signing key."""
        clean_sub = _require_non_empty_str(sub, "sub")
        clean_aud = _require_non_empty_str(aud, "aud")
        now = int(time.time())
        payload: dict[str, Any] = {
            "iss": self._issuer,
            "sub": clean_sub,
            "aud": clean_aud,
            "iat": now,
            "exp": now + int(expires_in_seconds),
            "jti": str(uuid.uuid4()),
            "amr": list(amr),
        }
        if email is not None:
            payload["email"] = email
        if email_verified is not None:
            payload["email_verified"] = email_verified
        if nonce is not None:
            payload["nonce"] = nonce
        return jwt.encode(
            payload,
            self._keys[self._active_kid],
            algorithm="EdDSA",
            headers={"kid": self._active_kid},
        )

    def verify_token(self, token: str, *, audience: str | None = None) -> dict[str, Any]:
        """Verify an EdDSA JWT against active and retiring keys matching its header kid."""
        if not isinstance(token, str) or not token.strip():
            raise UnauthorizedError("Missing or empty bearer token.")

        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise UnauthorizedError(f"Malformed JWT header: {exc}") from exc

        alg = header.get("alg")
        if alg != "EdDSA":
            raise UnauthorizedError(f"Unsupported JWT algorithm: {alg!r}.")

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid.strip() or kid not in self._keys:
            raise UnauthorizedError("Unknown or missing JWT signing key.")

        verify_aud = audience is not None
        try:
            claims = jwt.decode(
                token,
                self._keys[kid].public_key(),
                algorithms=["EdDSA"],
                issuer=self._issuer,
                audience=audience,
                options={
                    "require": ["exp", "iss", "sub"],
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": verify_aud,
                    "verify_signature": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise UnauthorizedError("Token has expired.") from exc
        except jwt.InvalidAudienceError as exc:
            raise UnauthorizedError("Token audience does not match.") from exc
        except jwt.InvalidIssuerError as exc:
            raise UnauthorizedError("Token issuer does not match.") from exc
        except jwt.InvalidTokenError as exc:
            raise UnauthorizedError(f"Invalid JWT: {exc}") from exc

        return dict(claims)
