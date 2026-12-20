"""Dev token minting and TTL/claim validation helpers (TASK-0068)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from authn.keyring import Ed25519Keyring

MAX_DEV_TOKEN_TTL_SECONDS = 86400


def clamp_dev_ttl(ttl_seconds: int) -> int:
    """Validate and clamp dev token TTL to [1, MAX_DEV_TOKEN_TTL_SECONDS]."""
    if ttl_seconds < 1:
        raise ValueError("ttl_seconds must be >= 1.")
    return min(int(ttl_seconds), MAX_DEV_TOKEN_TTL_SECONDS)


def load_seed_credentials(local_dir: Path) -> dict[str, Any]:
    """Load .local/seed-credentials.json if present."""
    creds_path = local_dir / "seed-credentials.json"
    if not creds_path.is_file():
        return {}
    try:
        data = json.loads(creds_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def resolve_user_seed_record(creds: dict[str, Any], user_ref: str) -> dict[str, Any] | None:
    """Find a seeded user record by alias or email."""
    users = creds.get("users")
    if not isinstance(users, dict):
        return None
    if user_ref in users and isinstance(users[user_ref], dict):
        return dict(users[user_ref])
    target = user_ref.strip().lower()
    for record in users.values():
        if isinstance(record, dict) and str(record.get("email", "")).lower() == target:
            return dict(record)
    return None


def mint_dev_token(
    keyring: Ed25519Keyring,
    *,
    sub: str,
    aud: str,
    email: str | None = None,
    scopes: Sequence[str] = ("openid", "profile", "email"),
    roles: Sequence[str] = (),
    workspace_id: str | None = None,
    ws_role: str | None = None,
    perms: Sequence[str] = (),
    ttl_seconds: int = 900,
) -> dict[str, Any]:
    """Mint a local EdDSA access token signed by the sandbox keyring."""
    effective_ttl = clamp_dev_ttl(ttl_seconds)
    token = keyring.mint_access_token(
        sub=sub,
        aud=aud,
        email=email,
        roles=tuple(roles),
        scopes=tuple(scopes),
        amr=("pwd",),
        workspace_id=workspace_id,
        ws_role=ws_role,
        perms=tuple(perms),
        expires_in_seconds=effective_ttl,
    )
    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": effective_ttl,
        "issuer": keyring.issuer,
        "kid": keyring.active_kid,
        "sub": sub,
        "aud": aud,
        "workspace_id": workspace_id,
        "ws_role": ws_role,
        "perms": sorted({p.strip().lower() for p in perms if p.strip()}),
    }
