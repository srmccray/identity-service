"""Pure domain RBAC policy engine with built-in roles and default-deny evaluation."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from core.errors import ValidationDomainError

_PERM_RE = re.compile(r"^([a-z][a-z0-9_-]*|\*):([a-z][a-z0-9_-]*|\*)$")

BUILTIN_ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "owner": frozenset({"*:*"}),
    "admin": frozenset(
        {
            "workspace:read",
            "workspace:write",
            "members:read",
            "members:write",
            "roles:read",
            "roles:write",
            "invitations:read",
            "invitations:write",
            "watchlist:read",
            "watchlist:write",
            "watchlist:delete",
        }
    ),
    "editor": frozenset({"workspace:read", "members:read", "watchlist:read", "watchlist:write"}),
    "viewer": frozenset({"workspace:read", "members:read", "watchlist:read"}),
}


def validate_permission(permission: str) -> str:
    """Validate and normalize a resource:action permission string."""
    cleaned = permission.strip().lower()
    if not _PERM_RE.match(cleaned):
        raise ValidationDomainError(
            f"Invalid permission {permission!r}; expected 'resource:action'."
        )
    return cleaned


def normalize_permissions(permissions: Sequence[str]) -> list[str]:
    """Validate, deduplicate, and sort a sequence of permission strings."""
    cleaned = {validate_permission(perm) for perm in permissions}
    if not cleaned:
        raise ValidationDomainError("Role must define at least one permission.")
    return sorted(cleaned)


def permission_matches(granted: str, required: str) -> bool:
    """Return True if a granted permission satisfies required (supports resource:* and *:*)."""
    if granted == "*:*" or granted == required:
        return True
    if ":" not in granted or ":" not in required:
        return False
    g_res, g_act = granted.split(":", 1)
    r_res, r_act = required.split(":", 1)
    if g_res == r_res and g_act == "*":
        return True
    if g_res == "*" and g_act == r_act:
        return True
    return False


def resolve_effective_permissions(
    role_names: Sequence[str],
    custom_roles: Mapping[str, Sequence[str]],
) -> list[str]:
    """Compute the sorted, deduplicated union of permissions granted by role_names."""
    effective: set[str] = set()
    for raw_role in role_names:
        role = raw_role.strip().lower()
        if role in BUILTIN_ROLE_PERMISSIONS:
            effective.update(BUILTIN_ROLE_PERMISSIONS[role])
        if role in custom_roles:
            effective.update(perm.strip().lower() for perm in custom_roles[role] if perm.strip())
    return sorted(effective)


def evaluate_permission(granted_permissions: Sequence[str], required_permission: str) -> bool:
    """Evaluate a required permission against granted permissions with strict default-deny."""
    if not isinstance(required_permission, str) or not required_permission.strip():
        return False
    req = required_permission.strip().lower()
    return any(permission_matches(perm.strip().lower(), req) for perm in granted_permissions if perm)
