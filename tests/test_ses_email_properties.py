"""Hypothesis property tests for password reset link URL encoding (TASK-0015)."""

from __future__ import annotations

import string
from urllib.parse import parse_qs, urlparse

from hypothesis import given
from hypothesis import strategies as st

from identity.email_port import build_password_reset_link, build_password_reset_message

_TOKEN_ALPHABET = string.ascii_letters + string.digits + "-_=+/"


@given(
    subdomain=st.from_regex(r"[a-z]{3,12}", fullmatch=True),
    trailing=st.sampled_from(["", "/", "//"]),
    token=st.text(alphabet=_TOKEN_ALPHABET, min_size=12, max_size=48),
    expires=st.integers(min_value=1, max_value=120),
)
def test_reset_link_always_round_trips_token_cleanly(
    subdomain: str, trailing: str, token: str, expires: int
) -> None:
    issuer = f"https://{subdomain}.stephenmccray.com{trailing}"
    link = build_password_reset_link(issuer, token)
    parsed = urlparse(link)

    assert parsed.scheme == "https"
    assert parsed.netloc == f"{subdomain}.stephenmccray.com"
    assert parsed.path == "/reset-password"
    assert "//" not in parsed.path
    assert parse_qs(parsed.query, keep_blank_values=True)["token"] == [token]

    _, body = build_password_reset_message(
        issuer=issuer,
        reset_token=token,
        expires_in_minutes=expires,
    )
    assert link in body
    assert f"{expires} minutes" in body
