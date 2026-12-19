"""Hypothesis property tests for M2M scope-subset and federation domain anti-spoofing."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from authn.federation import email_matches_allowed_domains
from authn.service_accounts import resolve_m2m_scopes
from core.errors import BadRequestError

_SCOPE_STRAT = st.from_regex(r"[a-z]{2,6}:[a-z]{2,6}", fullmatch=True)


@settings(max_examples=50, deadline=None)
@given(
    granted=st.lists(_SCOPE_STRAT, min_size=1, max_size=5, unique=True),
    requested=st.lists(_SCOPE_STRAT, min_size=1, max_size=5, unique=True),
)
def test_m2m_scopes_strict_subset_property(granted: list[str], requested: list[str]) -> None:
    if set(requested).issubset(set(granted)):
        result = resolve_m2m_scopes(granted, requested)
        assert set(result) == set(requested)
        assert set(result).issubset(set(granted))
    else:
        with pytest.raises(BadRequestError):
            resolve_m2m_scopes(granted, requested)


@settings(max_examples=50, deadline=None)
@given(
    local=st.from_regex(r"[a-z]{2,8}", fullmatch=True),
    domain=st.from_regex(r"[a-z]{3,8}\.com", fullmatch=True),
    prefix=st.from_regex(r"evil-", fullmatch=True),
)
def test_email_domain_matching_blocks_suffix_spoofing(
    local: str, domain: str, prefix: str
) -> None:
    assert email_matches_allowed_domains(f"{local}@{domain}", [domain]) is True
    assert email_matches_allowed_domains(f"{local.upper()}@{domain.upper()}", [domain]) is True
    assert email_matches_allowed_domains(f"{local}@{prefix}{domain}", [domain]) is False
    assert email_matches_allowed_domains(f"{local}@sub.{domain}", [domain]) is False
