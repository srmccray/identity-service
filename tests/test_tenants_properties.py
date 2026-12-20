"""Hypothesis property tests for workspace isolation, last-owner, and invitations."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from core.errors import BadRequestError, ForbiddenError
from tenants.domain import can_remove_member, ensure_workspace_member
from tenants.invitations import (
    generate_invitation_token,
    hash_invitation_token,
    validate_invitation_acceptance,
)


@settings(max_examples=60, deadline=None)
@given(
    members=st.dictionaries(
        keys=st.from_regex(r"u_[a-z0-9]{2,8}", fullmatch=True),
        values=st.sampled_from(["owner", "admin", "editor", "viewer"]),
        min_size=1,
        max_size=8,
    ),
    outsider=st.from_regex(r"x_[a-z0-9]{2,8}", fullmatch=True),
)
def test_disjoint_outsiders_denied_and_last_owner_invariant_holds(
    members: dict[str, str],
    outsider: str,
) -> None:
    with pytest.raises(ForbiddenError):
        ensure_workspace_member(members, outsider)

    owners = [uid for uid, role in members.items() if role == "owner"]
    for uid in members:
        allowed = can_remove_member(members, uid)
        if members[uid] == "owner" and len(owners) == 1:
            assert allowed is False
        else:
            assert allowed is True


@settings(max_examples=40, deadline=None)
@given(
    already_used=st.booleans(),
    revoked=st.booleans(),
    offset_minutes=st.integers(min_value=-120, max_value=120),
)
def test_invitation_acceptance_rejects_used_revoked_or_expired_tokens(
    already_used: bool,
    revoked: bool,
    offset_minutes: int,
) -> None:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=offset_minutes)
    accepted_at = now - timedelta(minutes=5) if already_used else None
    revoked_at = now - timedelta(minutes=5) if revoked else None

    if already_used or revoked or offset_minutes <= 0:
        with pytest.raises(BadRequestError):
            validate_invitation_acceptance(
                invited_email="elena@example.com",
                accepting_email="ELENA@example.com",
                expires_at=expires_at,
                accepted_at=accepted_at,
                revoked_at=revoked_at,
                now=now,
            )
    else:
        validate_invitation_acceptance(
            invited_email="elena@example.com",
            accepting_email="ELENA@example.com",
            expires_at=expires_at,
            accepted_at=accepted_at,
            revoked_at=revoked_at,
            now=now,
        )


@settings(max_examples=30, deadline=None)
@given(st.integers(min_value=1, max_value=10))
def test_generated_invitation_tokens_hash_deterministically(_n: int) -> None:
    raw, digest = generate_invitation_token()
    assert raw.startswith("wsinv_")
    assert hash_invitation_token(raw) == digest
    assert digest != raw


def test_membership_check_returns_role_and_denies_unknown_member() -> None:
    members = {"u_owner": "owner", "u_editor": "editor"}
    assert ensure_workspace_member(members, "u_editor") == "editor"
    assert can_remove_member(members, "u_missing") is False
    with pytest.raises(ForbiddenError, match="member"):
        ensure_workspace_member(members, "u_outsider")
