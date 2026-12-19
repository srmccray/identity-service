"""Pure RFC 7636 S256 PKCE validation, challenge derivation, and constant-time verification."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re

from core.errors import BadRequestError

_CODE_VERIFIER_RE = re.compile(r"^[A-Za-z0-9\-._~]{43,128}$")
_CODE_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")


def validate_code_verifier(verifier: str) -> str:
    """Validate an RFC 7636 PKCE code_verifier (43-128 unreserved ASCII chars)."""
    if not isinstance(verifier, str) or not _CODE_VERIFIER_RE.fullmatch(verifier):
        raise BadRequestError(
            "Invalid PKCE code_verifier: must be 43-128 unreserved ASCII characters."
        )
    return verifier


def validate_code_challenge(challenge: str) -> str:
    """Validate an RFC 7636 S256 PKCE code_challenge (unpadded base64url, 43-128 chars)."""
    if not isinstance(challenge, str) or not _CODE_CHALLENGE_RE.fullmatch(challenge):
        raise BadRequestError(
            "Invalid PKCE code_challenge: must be unpadded base64url (43-128 characters)."
        )
    return challenge


def compute_s256_challenge(verifier: str) -> str:
    """Compute BASE64URL(SHA256(ASCII(code_verifier))) without trailing '=' padding."""
    validated = validate_code_verifier(verifier)
    digest = hashlib.sha256(validated.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def verify_pkce_s256(verifier: str, challenge: str) -> bool:
    """Verify an S256 PKCE code_verifier against code_challenge in constant time."""
    if not isinstance(verifier, str) or not isinstance(challenge, str):
        return False
    if not _CODE_VERIFIER_RE.fullmatch(verifier):
        return False
    if not _CODE_CHALLENGE_RE.fullmatch(challenge):
        return False
    expected = compute_s256_challenge(verifier)
    return hmac.compare_digest(expected, challenge)
