"""Hypothesis property tests for RFC 6238 TOTP and WebAuthn sign_count replay guards."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from authn.passkeys import b64url_decode, b64url_encode, validate_sign_count
from authn.totp import compute_totp_code, generate_totp_secret, verify_totp_code


@settings(max_examples=50, deadline=None)
@given(
    time_step=st.integers(min_value=10, max_value=100_000_000),
    offset_steps=st.integers(min_value=-5, max_value=5),
)
def test_totp_accepts_within_skew_and_rejects_replay(time_step: int, offset_steps: int) -> None:
    secret = generate_totp_secret()
    code = compute_totp_code(secret, time_step)
    assert len(code) == 6 and code.isdigit()

    now_ts = (time_step + offset_steps) * 30.0
    matched = verify_totp_code(secret_b32=secret, code=code, now_timestamp=now_ts, skew_windows=1)
    if abs(offset_steps) <= 1:
        assert matched == time_step
        # Replaying with last_used_step == matched must always fail
        assert (
            verify_totp_code(
                secret_b32=secret,
                code=code,
                now_timestamp=now_ts,
                last_used_step=matched,
                skew_windows=1,
            )
            is None
        )
    else:
        assert matched is None or matched != time_step


@settings(max_examples=60, deadline=None)
@given(
    stored=st.integers(min_value=0, max_value=1000),
    incoming=st.integers(min_value=-5, max_value=1000),
)
def test_sign_count_rejects_non_monotonic_regressions(stored: int, incoming: int) -> None:
    ok = validate_sign_count(stored, incoming)
    if incoming < 0:
        assert ok is False
    elif stored == 0 and incoming == 0:
        assert ok is True
    else:
        assert ok is (incoming > stored)


@settings(max_examples=40, deadline=None)
@given(raw=st.binary(min_size=0, max_size=128))
def test_b64url_round_trip(raw: bytes) -> None:
    assert b64url_decode(b64url_encode(raw)) == raw


def test_totp_edge_cases_and_rfc_6238_vector() -> None:
    secret = generate_totp_secret()
    assert len(secret) == 32
    assert "=" not in secret

    # RFC 6238 SHA-1 test vector (secret="12345678901234567890", T=59 -> step=1 -> 287082)
    rfc_b32 = "gezdgn bvgy3tqojq gezdgnbvgy3tqojq"
    assert compute_totp_code(rfc_b32, 1) == "287082"
    assert verify_totp_code(secret_b32=rfc_b32, code="287082", now_timestamp=59.0) == 1
    assert verify_totp_code(secret_b32=rfc_b32, code="12345", now_timestamp=59.0) is None
    assert verify_totp_code(secret_b32=rfc_b32, code="abcdef", now_timestamp=59.0) is None
    assert verify_totp_code(secret_b32=rfc_b32, code="287082", now_timestamp=30.0, last_used_step=0) == 1
    # Step 0 must be accepted (candidate_step < 0, not <= 0)
    code_zero = compute_totp_code(rfc_b32, 0)
    assert verify_totp_code(secret_b32=rfc_b32, code=code_zero, now_timestamp=0.0) == 0
    # Negative candidate skipped cleanly without breaking before step 0
    assert verify_totp_code(secret_b32=rfc_b32, code=code_zero, now_timestamp=5.0, skew_windows=2) == 0
    # Default now_timestamp path matches current live step
    import time

    live_code = compute_totp_code(secret, int(time.time() // 30))
    assert verify_totp_code(secret_b32=secret, code=live_code) is not None
