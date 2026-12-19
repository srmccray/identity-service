"""Hypothesis property tests for email allowlist matching (core.access_policy)."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from core.access_policy import is_email_allowed

_EMAIL_STRATEGY = st.builds(
    lambda user, domain: f"{user}@{domain}.example",
    user=st.from_regex(r"[a-z0-9]{2,12}", fullmatch=True),
    domain=st.from_regex(r"[a-z0-9]{2,10}", fullmatch=True),
)


@given(candidate=_EMAIL_STRATEGY)
def test_empty_allowlist_allows_every_email(candidate: str) -> None:
    assert is_email_allowed(candidate, []) is True


@given(
    allowed=_EMAIL_STRATEGY,
    candidate=_EMAIL_STRATEGY,
    spaces=st.sampled_from(["", " ", "  "]),
    uppercase=st.booleans(),
)
def test_non_empty_allowlist_is_case_insensitive_and_strict(
    allowed: str,
    candidate: str,
    spaces: str,
    uppercase: bool,
) -> None:
    formatted_allowed = f"{spaces}{allowed.upper() if uppercase else allowed}{spaces}"
    assert is_email_allowed(allowed.swapcase(), [formatted_allowed]) is True
    expected = candidate.strip().lower() == allowed.strip().lower()
    assert is_email_allowed(f"{spaces}{candidate}", [formatted_allowed]) is expected
