"""Unit and Hypothesis property tests for identity_client.bff_session."""

from __future__ import annotations

import hashlib
import string

import pytest
from hypothesis import given
from hypothesis import strategies as st
from identity_client.bff_session import (
    b64url_encode,
    csrf_matches,
    decode_signed_state,
    encode_signed_state,
    generate_pkce_pair,
    is_owner_email,
    parse_owner_emails,
    sanitize_return_to,
)


def test_sanitize_return_to_allows_relative_paths_and_blocks_open_redirects() -> None:
    assert sanitize_return_to(None) == "/"
    assert sanitize_return_to("") == "/"
    assert sanitize_return_to("   ") == "/"
    assert sanitize_return_to("/dashboard?tab=1#top") == "/dashboard?tab=1#top"
    assert sanitize_return_to("https://evil.example/steal") == "/"
    assert sanitize_return_to("//evil.example/steal") == "/"
    assert sanitize_return_to("/\\evil.example") == "/"
    assert sanitize_return_to("/bad\nheader") == "/"
    assert sanitize_return_to("/bad\x7fchar") == "/"


def test_signed_state_rejects_tampering_wrong_key_and_expiry() -> None:
    token = encode_signed_state(
        "state-secret-key",
        state="st-1",
        code_verifier="ver-1",
        return_to="/movies",
        now_ts=1_000,
        ttl_seconds=300,
    )
    decoded = decode_signed_state("state-secret-key", token, now_ts=1_300)
    assert decoded == {"state": "st-1", "code_verifier": "ver-1", "return_to": "/movies"}

    with pytest.raises(ValueError, match="expired"):
        decode_signed_state("state-secret-key", token, now_ts=1_301)

    with pytest.raises(ValueError, match="signature"):
        decode_signed_state("wrong-key", token, now_ts=1_100)

    with pytest.raises(ValueError, match="malformed"):
        decode_signed_state("state-secret-key", "no-dot", now_ts=1_100)

    with pytest.raises(ValueError, match="malformed"):
        decode_signed_state("state-secret-key", f"{token}.extra", now_ts=1_100)

    with pytest.raises(ValueError, match="state_signing_key"):
        encode_signed_state("  ", state="s", code_verifier="v", return_to="/", now_ts=1_000)


def test_csrf_and_owner_allowlist_helpers() -> None:
    assert csrf_matches("abc", "abc") is True
    assert csrf_matches("abc", "def") is False
    assert csrf_matches("", "") is False
    assert csrf_matches(None, "abc") is False

    owners = parse_owner_emails(" Alice@Example.com , , bob@example.com ")
    assert owners == frozenset({"alice@example.com", "bob@example.com"})
    assert parse_owner_emails(["A@B.COM", "  "]) == frozenset({"a@b.com"})
    assert is_owner_email("alice@example.com", owners) is True
    assert is_owner_email("ALICE@example.com", owners) is True
    assert is_owner_email("mallory@example.com", owners) is False
    assert is_owner_email(None, owners) is False
    assert is_owner_email("alice@example.com", frozenset()) is False


@given(st.text(alphabet=string.ascii_letters + string.digits + "-_~.", min_size=43, max_size=96))
def test_property_pkce_s256_matches_rfc7636(verifier: str) -> None:
    raw, challenge = generate_pkce_pair(verifier)
    assert raw == verifier
    assert challenge == b64url_encode(hashlib.sha256(verifier.encode("ascii")).digest())


@given(st.text(max_size=120))
def test_property_sanitize_return_to_never_returns_external_or_control_chars(raw: str) -> None:
    cleaned = sanitize_return_to(raw)
    assert cleaned.startswith("/")
    assert not cleaned.startswith("//")
    assert not cleaned.startswith("/\\")
    assert all(32 <= ord(ch) != 127 for ch in cleaned)


@given(
    key=st.text(alphabet=string.ascii_letters + string.digits, min_size=8, max_size=32),
    state=st.text(alphabet=string.ascii_letters + string.digits + "-_", min_size=4, max_size=24),
    verifier=st.text(alphabet=string.ascii_letters + string.digits + "-_", min_size=8, max_size=48),
    path=st.text(alphabet=string.ascii_lowercase + "/_-", min_size=0, max_size=24),
)
def test_property_signed_state_round_trip(key: str, state: str, verifier: str, path: str) -> None:
    token = encode_signed_state(key, state=state, code_verifier=verifier, return_to=path, now_ts=5_000)
    decoded = decode_signed_state(key, token, now_ts=5_100)
    assert decoded["state"] == state
    assert decoded["code_verifier"] == verifier
    assert decoded["return_to"] == sanitize_return_to(path)
