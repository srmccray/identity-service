"""Hypothesis property-based tests for Ed25519Keyring invariants."""

from __future__ import annotations

import base64
import json
import string

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from hypothesis import given
from hypothesis import strategies as st

from authn.keyring import Ed25519Keyring
from core.errors import UnauthorizedError

_ID_ALPHABET = string.ascii_letters + string.digits + "-_."
_NON_EMPTY_ID = st.text(alphabet=_ID_ALPHABET, min_size=1, max_size=32)
_SCOPE_TOKEN = st.text(alphabet=string.ascii_lowercase + string.digits + ":_-", min_size=1, max_size=20)
_AUD_STRATEGY = st.one_of(
    _NON_EMPTY_ID,
    st.lists(_NON_EMPTY_ID, min_size=1, max_size=4, unique=True),
)
_EMAIL_STRATEGY = st.one_of(
    st.none(),
    st.builds(lambda user, host: f"{user}@{host}.example", _NON_EMPTY_ID, _SCOPE_TOKEN),
)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _flip_signature_char(token: str) -> str:
    header_b64, payload_b64, sig_b64 = token.split(".")
    replacement = "A" if sig_b64[0] != "A" else "B"
    return f"{header_b64}.{payload_b64}.{replacement}{sig_b64[1:]}"


def _replace_header(token: str, **updates: str) -> str:
    header_b64, payload_b64, sig_b64 = token.split(".")
    padded = header_b64 + "=" * (-len(header_b64) % 4)
    header = json.loads(base64.urlsafe_b64decode(padded))
    header.update(updates)
    encoded_header = _b64url_encode(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    )
    return f"{encoded_header}.{payload_b64}.{sig_b64}"


@given(
    issuer_slug=_SCOPE_TOKEN,
    sub=_NON_EMPTY_ID,
    aud=_AUD_STRATEGY,
    email=_EMAIL_STRATEGY,
    roles=st.lists(_NON_EMPTY_ID, max_size=4),
    scopes=st.lists(_SCOPE_TOKEN, max_size=4),
    amr=st.lists(_SCOPE_TOKEN, max_size=3),
    workspace_id=st.one_of(st.none(), _NON_EMPTY_ID),
    jti=st.one_of(st.none(), _NON_EMPTY_ID),
)
def test_access_token_roundtrip_across_key_rotation(
    issuer_slug: str,
    sub: str,
    aud: str | list[str],
    email: str | None,
    roles: list[str],
    scopes: list[str],
    amr: list[str],
    workspace_id: str | None,
    jti: str | None,
) -> None:
    issuer = f"https://{issuer_slug}.auth.test"
    keyring = Ed25519Keyring.from_private_keys(
        active_kid="kid-1",
        keys={"kid-1": Ed25519PrivateKey.generate()},
        issuer=issuer,
    )

    token_before = keyring.mint_access_token(
        sub=sub,
        aud=aud,
        email=email,
        roles=roles,
        scopes=scopes,
        amr=amr,
        workspace_id=workspace_id,
        jti=jti,
    )

    keyring.rotate_key("kid-2", Ed25519PrivateKey.generate())
    token_after = keyring.mint_access_token(
        sub=sub,
        aud=aud,
        email=email,
        roles=roles,
        scopes=scopes,
        amr=amr,
        workspace_id=workspace_id,
        jti=jti,
    )

    jwks = keyring.public_jwks()
    assert [item["kid"] for item in jwks["keys"]] == ["kid-2", "kid-1"]
    assert all("d" not in item for item in jwks["keys"])

    expected_aud = aud if isinstance(aud, str) else aud[0]
    for token in (token_before, token_after):
        claims = keyring.verify_token(token, audience=expected_aud)
        assert claims["iss"] == issuer
        assert claims["sub"] == sub
        assert claims["aud"] == aud
        assert claims["roles"] == roles
        assert claims["scope"].split() == scopes
        assert claims["amr"] == amr
        assert claims.get("email") == email
        assert claims.get("workspace_id") == workspace_id
        if jti is not None:
            assert claims["jti"] == jti


@given(
    sub=_NON_EMPTY_ID,
    aud=_NON_EMPTY_ID,
    wrong_aud=_NON_EMPTY_ID,
    unknown_kid=_NON_EMPTY_ID,
    bad_alg=st.sampled_from(["HS256", "RS256", "ES256", "none"]),
)
def test_mutated_signature_wrong_aud_unknown_kid_and_bad_alg_fail_closed(
    sub: str,
    aud: str,
    wrong_aud: str,
    unknown_kid: str,
    bad_alg: str,
) -> None:
    keyring = Ed25519Keyring.generate(issuer="https://auth.prop.test", kid="kid-active")
    token = keyring.mint_access_token(sub=sub, aud=aud)

    with pytest.raises(UnauthorizedError):
        keyring.verify_token(_flip_signature_char(token), audience=aud)

    if wrong_aud != aud:
        with pytest.raises(UnauthorizedError):
            keyring.verify_token(token, audience=wrong_aud)

    if unknown_kid != "kid-active":
        with pytest.raises(UnauthorizedError):
            keyring.verify_token(_replace_header(token, kid=unknown_kid), audience=aud)

    with pytest.raises(UnauthorizedError):
        keyring.verify_token(_replace_header(token, alg=bad_alg), audience=aud)
