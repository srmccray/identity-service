"""Pure domain invariants for workspaces, slugs, memberships, and isolation."""

from __future__ import annotations

import re
from collections.abc import Mapping

from core.errors import BadRequestError, ForbiddenError, ValidationDomainError

_SLUG_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?$")
MANAGER_ROLES = frozenset({"owner", "admin"})
BUILTIN_WORKSPACE_ROLES = frozenset({"owner", "admin", "editor", "viewer"})


def normalize_workspace_name(name: str) -> str:
    """Validate and trim a workspace display name."""
    cleaned = name.strip()
    if not cleaned or len(cleaned) > 128:
        raise ValidationDomainError("Workspace name must be between 1 and 128 characters.")
    return cleaned


def normalize_workspace_slug(slug: str) -> str:
    """Validate and normalize a URL-safe workspace slug."""
    cleaned = slug.strip().lower()
    if not _SLUG_RE.match(cleaned):
        raise ValidationDomainError(
            "Workspace slug must be 1-64 lowercase alphanumeric or hyphen characters."
        )
    return cleaned


def normalize_role_name(role: str) -> str:
    """Validate and normalize a workspace role name."""
    cleaned = role.strip().lower()
    if not cleaned or len(cleaned) > 64 or not re.match(r"^[a-z][a-z0-9_:-]*$", cleaned):
        raise ValidationDomainError("Role name must start with a letter and contain [a-z0-9_:-].")
    return cleaned


def ensure_workspace_member(memberships: Mapping[str, str], user_id: str) -> str:
    """Return user's role in workspace or raise ForbiddenError with zero metadata leakage."""
    role = memberships.get(user_id)
    if not role:
        raise ForbiddenError("Not a member of this workspace.")
    return role


def ensure_workspace_manager(memberships: Mapping[str, str], user_id: str) -> str:
    """Ensure caller holds owner or admin role in the workspace."""
    role = ensure_workspace_member(memberships, user_id)
    if role not in MANAGER_ROLES:
        raise ForbiddenError("Workspace owner or admin role is required.")
    return role


def can_remove_member(memberships: Mapping[str, str], target_user_id: str) -> bool:
    """Return True iff removing target_user_id preserves at least one active owner."""
    if target_user_id not in memberships:
        return False
    if memberships[target_user_id] != "owner":
        return True
    owner_count = sum(1 for role in memberships.values() if role == "owner")
    return owner_count > 1


def ensure_not_last_owner(memberships: Mapping[str, str], target_user_id: str) -> None:
    """Raise BadRequestError when removing or demoting would leave zero owners."""
    if not can_remove_member(memberships, target_user_id):
        raise BadRequestError("Cannot remove or demote the last owner of a workspace.")
