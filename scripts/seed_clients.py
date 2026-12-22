"""Declarative, idempotent OIDC client seeder supporting --dry-run and --apply."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

_COMPARE_FIELDS = (
    "display_name",
    "redirect_uris",
    "allowed_scopes",
    "allowed_auth_methods",
    "logo_url",
    "accent_color",
    "is_public",
)


def _normalize_client(entry: dict[str, Any]) -> dict[str, Any]:
    client_id = str(entry.get("client_id", "")).strip()
    if not client_id:
        raise ValueError("Each client entry must define a non-empty 'client_id'.")
    redirect_uris = list(dict.fromkeys(str(u).strip() for u in entry.get("redirect_uris", []) if str(u).strip()))
    if not redirect_uris:
        raise ValueError(f"Client '{client_id}' must define at least one redirect_uri.")
    allowed_scopes = list(
        dict.fromkeys(
            str(s).strip()
            for s in entry.get("allowed_scopes", ["openid", "profile", "email", "offline_access"])
            if str(s).strip()
        )
    )
    raw_methods = entry.get("allowed_auth_methods") or ["password", "google", "passkey"]
    allowed_auth_methods = list(
        dict.fromkeys(str(m).strip().lower() for m in raw_methods if str(m).strip())
    )
    accent = entry.get("accent_color")
    accent_clean = str(accent).strip().lower() if isinstance(accent, str) and accent.strip() else None
    logo = entry.get("logo_url")
    logo_clean = str(logo).strip() if isinstance(logo, str) and logo.strip() else None
    return {
        "client_id": client_id,
        "display_name": str(entry.get("display_name") or client_id).strip(),
        "redirect_uris": redirect_uris,
        "allowed_scopes": allowed_scopes,
        "allowed_auth_methods": allowed_auth_methods,
        "logo_url": logo_clean,
        "accent_color": accent_clean,
        "is_public": bool(entry.get("is_public", True)),
    }


def load_client_manifest(config_path: Path) -> list[dict[str, Any]]:
    """Load and validate a JSON manifest (either a list or {'clients': [...]})."""
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    entries = raw.get("clients") if isinstance(raw, dict) else raw
    if not isinstance(entries, list):
        raise ValueError("Client manifest must be a JSON array or an object with a 'clients' array.")
    normalized = [_normalize_client(item) for item in entries]
    ids = [item["client_id"] for item in normalized]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate client_id found in manifest.")
    return normalized


def plan_client_sync(
    desired: list[dict[str, Any]],
    existing: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute deterministic create/update/unchanged actions between desired and existing clients."""
    existing_map = {str(item["client_id"]): _normalize_client(item) for item in existing}
    plan: list[dict[str, Any]] = []
    for raw_item in desired:
        item = _normalize_client(raw_item)
        cid = item["client_id"]
        current = existing_map.get(cid)
        if current is None:
            plan.append({"action": "create", "client_id": cid, "payload": item})
            continue
        diff: dict[str, Any] = {}
        for field in _COMPARE_FIELDS:
            if item[field] != current[field]:
                diff[field] = item[field]
        if diff:
            plan.append({"action": "update", "client_id": cid, "payload": diff})
        else:
            plan.append({"action": "unchanged", "client_id": cid, "payload": {}})
    return plan


def apply_client_sync(
    client: httpx.Client,
    *,
    desired: list[dict[str, Any]],
    admin_key: str,
    apply: bool = False,
) -> dict[str, Any]:
    """Preview or apply declarative OIDC client updates against /v1/admin/clients."""
    headers = {"X-Admin-Key": admin_key}
    list_resp = client.get("/v1/admin/clients", headers=headers)
    list_resp.raise_for_status()
    existing_items = list_resp.json().get("items", [])
    plan = plan_client_sync(desired, existing_items)

    if not apply:
        return {"applied": False, "actions": plan}

    executed: list[dict[str, Any]] = []
    for step in plan:
        action = step["action"]
        cid = step["client_id"]
        if action == "create":
            resp = client.post("/v1/admin/clients", headers=headers, json=step["payload"])
            resp.raise_for_status()
        elif action == "update":
            resp = client.patch(f"/v1/admin/clients/{cid}", headers=headers, json=step["payload"])
            resp.raise_for_status()
        executed.append({"action": action, "client_id": cid})
    return {"applied": True, "actions": executed}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Idempotently seed OIDC clients from a JSON manifest.")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--base-url", default="https://auth.stephenmccray.com")
    parser.add_argument("--admin-key", default=os.environ.get("IDENTITY_ADMIN_API_KEY", ""))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, *, http_client: httpx.Client | None = None) -> int:
    """CLI entrypoint for seeding OIDC clients declaratively."""
    args = _parse_args(argv)
    if not args.admin_key:
        sys.stderr.write("ERROR: --admin-key or IDENTITY_ADMIN_API_KEY is required.\n")
        return 1
    try:
        desired = load_client_manifest(args.config)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        sys.stderr.write(f"ERROR: invalid manifest: {exc}\n")
        return 1

    if http_client is not None:
        result = apply_client_sync(
            http_client, desired=desired, admin_key=args.admin_key, apply=bool(args.apply)
        )
    else:
        with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=15.0) as client:
            result = apply_client_sync(
                client, desired=desired, admin_key=args.admin_key, apply=bool(args.apply)
            )
    sys.stdout.write(json.dumps(result, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
