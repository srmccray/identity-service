"""Hypothesis set-algebra property tests for RBAC policy evaluation."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from authz.domain import evaluate_permission, resolve_effective_permissions

_PERM_STRAT = st.from_regex(r"[a-z]{2,6}:[a-z]{2,6}", fullmatch=True)


@settings(max_examples=60, deadline=None)
@given(
    role_a_perms=st.lists(_PERM_STRAT, min_size=1, max_size=5, unique=True),
    role_b_perms=st.lists(_PERM_STRAT, min_size=1, max_size=5, unique=True),
    probe=_PERM_STRAT,
)
def test_rbac_default_deny_and_monotonic_union(
    role_a_perms: list[str],
    role_b_perms: list[str],
    probe: str,
) -> None:
    custom = {"role_a": role_a_perms, "role_b": role_b_perms}

    # Default-deny with zero roles
    assert evaluate_permission(resolve_effective_permissions([], custom), probe) is False

    perms_a = resolve_effective_permissions(["role_a"], custom)
    perms_ab = resolve_effective_permissions(["role_a", "role_b"], custom)

    # Monotonic union: adding role_b never revokes permissions granted by role_a
    assert set(perms_a).issubset(set(perms_ab))
    if evaluate_permission(perms_a, probe):
        assert evaluate_permission(perms_ab, probe) is True

    # Exact match iff probe in union
    assert evaluate_permission(perms_ab, probe) is (probe in set(role_a_perms) | set(role_b_perms))


@settings(max_examples=40, deadline=None)
@given(probe=_PERM_STRAT)
def test_owner_wildcard_grants_every_valid_permission(probe: str) -> None:
    owner_perms = resolve_effective_permissions(["owner"], {})
    assert evaluate_permission(owner_perms, probe) is True
