"""Declarative dev seed manifest schema and round-trip parser (TASK-0067)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SeedClient(BaseModel):
    """Inline OIDC client definition in a dev seed manifest."""

    model_config = ConfigDict(extra="forbid")

    client_id: str = Field(min_length=1)
    display_name: str = Field(min_length=1)
    redirect_uris: list[str] = Field(min_length=1)
    allowed_scopes: list[str] = Field(
        default_factory=lambda: ["openid", "profile", "email", "offline_access"]
    )
    logo_url: str | None = None
    accent_color: str | None = None
    is_public: bool = True


class SeedUser(BaseModel):
    """Seeded local user alias and email (credentials generated at runtime)."""

    model_config = ConfigDict(extra="forbid")

    alias: str = Field(min_length=1)
    email: str = Field(min_length=3)


class SeedWorkspaceMember(BaseModel):
    """Workspace member invitation/assignment entry."""

    model_config = ConfigDict(extra="forbid")

    alias: str = Field(min_length=1)
    role: str = Field(default="viewer", min_length=1)


class SeedCustomRole(BaseModel):
    """Custom workspace role and permission set."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    permissions: list[str] = Field(min_length=1)
    assigned_aliases: list[str] = Field(default_factory=list)


class SeedWorkspace(BaseModel):
    """Seeded workspace with owner, members, and optional custom roles."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1)
    name: str = Field(min_length=1)
    owner_alias: str = Field(min_length=1)
    members: list[SeedWorkspaceMember] = Field(default_factory=list)
    custom_roles: list[SeedCustomRole] = Field(default_factory=list)


class SeedServiceAccount(BaseModel):
    """Seeded M2M service account definition."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    owner_alias: str = Field(min_length=1)
    allowed_scopes: list[str] = Field(min_length=1)
    workspace_slug: str | None = None


class SeedWebhook(BaseModel):
    """Seeded local webhook subscriber definition."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1)
    event_types: list[str] = Field(min_length=1)


class DevSeedSpec(BaseModel):
    """Root declarative seed specification."""

    model_config = ConfigDict(extra="forbid")

    client_manifests: list[str] = Field(default_factory=list)
    extra_clients: list[SeedClient] = Field(default_factory=list)
    users: list[SeedUser] = Field(default_factory=list)
    workspaces: list[SeedWorkspace] = Field(default_factory=list)
    service_accounts: list[SeedServiceAccount] = Field(default_factory=list)
    webhooks: list[SeedWebhook] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_unique_identifiers(self) -> DevSeedSpec:
        aliases = [u.alias for u in self.users]
        if len(aliases) != len(set(aliases)):
            raise ValueError("Duplicate user alias in dev seed.")
        emails = [u.email.lower() for u in self.users]
        if len(emails) != len(set(emails)):
            raise ValueError("Duplicate user email in dev seed.")
        slugs = [w.slug for w in self.workspaces]
        if len(slugs) != len(set(slugs)):
            raise ValueError("Duplicate workspace slug in dev seed.")
        sa_names = [s.name for s in self.service_accounts]
        if len(sa_names) != len(set(sa_names)):
            raise ValueError("Duplicate service account name in dev seed.")
        return self


def parse_dev_seed_json(raw_json: str) -> DevSeedSpec:
    """Parse and validate a dev seed JSON string."""
    data: Any = json.loads(raw_json)
    return DevSeedSpec.model_validate(data)


def dump_dev_seed_json(spec: DevSeedSpec) -> str:
    """Serialize a DevSeedSpec deterministically for round-trip persistence."""
    return json.dumps(spec.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def load_dev_seed_spec(path: Path) -> DevSeedSpec:
    """Load and validate a dev seed JSON file from disk."""
    return parse_dev_seed_json(path.read_text(encoding="utf-8"))


_CLIENT_COMPARE_FIELDS = (
    "display_name",
    "redirect_uris",
    "allowed_scopes",
    "logo_url",
    "accent_color",
    "is_public",
)


def _normalize_client(entry: dict[str, Any]) -> dict[str, Any]:
    client_id = str(entry.get("client_id", "")).strip()
    if not client_id:
        raise ValueError("Client entry must define a non-empty 'client_id'.")
    redirects = list(
        dict.fromkeys(str(u).strip() for u in entry.get("redirect_uris", []) if str(u).strip())
    )
    scopes = list(
        dict.fromkeys(
            str(s).strip()
            for s in entry.get("allowed_scopes", ["openid", "profile", "email", "offline_access"])
            if str(s).strip()
        )
    )
    accent = entry.get("accent_color")
    logo = entry.get("logo_url")
    return {
        "client_id": client_id,
        "display_name": str(entry.get("display_name") or client_id).strip(),
        "redirect_uris": redirects,
        "allowed_scopes": scopes,
        "logo_url": str(logo).strip() if isinstance(logo, str) and logo.strip() else None,
        "accent_color": (
            str(accent).strip().lower() if isinstance(accent, str) and accent.strip() else None
        ),
        "is_public": bool(entry.get("is_public", True)),
    }


def load_client_manifest_entries(config_path: Path) -> list[dict[str, Any]]:
    """Load OIDC client entries from a JSON manifest file."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    entries = raw.get("clients") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise ValueError("Client manifest must be a list or an object with 'clients'.")
    return [_normalize_client(item) for item in entries]


def plan_client_sync(
    desired: list[dict[str, Any]],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute deterministic create/update/unchanged steps for OIDC clients."""
    existing_map = {str(item["client_id"]): _normalize_client(item) for item in existing}
    plan: list[dict[str, Any]] = []
    for raw_item in desired:
        item = _normalize_client(raw_item)
        cid = item["client_id"]
        current = existing_map.get(cid)
        if current is None:
            plan.append({"action": "create", "client_id": cid, "payload": item})
            continue
        diff = {f: item[f] for f in _CLIENT_COMPARE_FIELDS if item[f] != current[f]}
        if diff:
            plan.append({"action": "update", "client_id": cid, "payload": diff})
    return plan
