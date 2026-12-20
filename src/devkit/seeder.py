"""Idempotent declarative dev seeder operating strictly via public frontdoor APIs."""

from __future__ import annotations

import json
import os
import secrets
from pathlib import Path
from typing import Any

import httpx

from devkit.seed_model import (
    DevSeedSpec,
    load_client_manifest_entries,
    load_dev_seed_spec,
    plan_client_sync,
)


def _load_or_init_creds(creds_path: Path) -> dict[str, Any]:
    if creds_path.is_file():
        try:
            data = json.loads(creds_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {"users": {}, "workspaces": {}, "service_accounts": {}, "webhooks": {}}


def _save_creds(creds_path: Path, creds: dict[str, Any]) -> None:
    creds_path.parent.mkdir(parents=True, exist_ok=True)
    creds_path.write_text(json.dumps(creds, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    try:
        os.chmod(creds_path, 0o600)
    except OSError:
        pass


async def _sync_clients(
    client: httpx.AsyncClient,
    *,
    spec: DevSeedSpec,
    repo_root: Path,
    admin_key: str,
) -> int:
    desired: list[dict[str, Any]] = []
    for rel_manifest in spec.client_manifests:
        desired.extend(load_client_manifest_entries(repo_root / rel_manifest))
    for extra in spec.extra_clients:
        desired.append(extra.model_dump(mode="json"))

    headers = {"X-Admin-Key": admin_key}
    existing_resp = await client.get("/v1/admin/clients", headers=headers)
    existing_resp.raise_for_status()
    plan = plan_client_sync(desired, existing_resp.json().get("items", []))
    for step in plan:
        cid = step["client_id"]
        if step["action"] == "create":
            r = await client.post("/v1/admin/clients", headers=headers, json=step["payload"])
            r.raise_for_status()
        elif step["action"] == "update":
            r = await client.patch(f"/v1/admin/clients/{cid}", headers=headers, json=step["payload"])
            r.raise_for_status()
    return len(desired)


async def _ensure_users(
    client: httpx.AsyncClient,
    *,
    spec: DevSeedSpec,
    creds: dict[str, Any],
) -> dict[str, str]:
    users_creds: dict[str, Any] = creds.setdefault("users", {})
    tokens: dict[str, str] = {}
    for user_spec in spec.users:
        rec = users_creds.get(user_spec.alias)
        password = (
            str(rec["password"])
            if isinstance(rec, dict) and rec.get("password")
            else f"Dev!{secrets.token_urlsafe(12)}9a"
        )
        reg = await client.post(
            "/v1/users",
            json={"email": user_spec.email, "password": password},
        )
        if reg.status_code == 409:
            pass
        else:
            reg.raise_for_status()

        login = await client.post(
            "/v1/auth/login",
            json={"email": user_spec.email, "password": password},
        )
        login.raise_for_status()
        login_data = login.json()
        user_id = str(login_data["user"]["id"])
        tokens[user_spec.alias] = str(login_data["access_token"])
        users_creds[user_spec.alias] = {
            "alias": user_spec.alias,
            "id": user_id,
            "email": user_spec.email,
            "password": password,
        }
    return tokens


async def _ensure_workspaces(
    client: httpx.AsyncClient,
    *,
    spec: DevSeedSpec,
    creds: dict[str, Any],
    tokens: dict[str, str],
) -> None:
    ws_creds: dict[str, Any] = creds.setdefault("workspaces", {})
    users_creds: dict[str, Any] = creds.get("users", {})
    for ws_spec in spec.workspaces:
        owner_headers = {"Authorization": f"Bearer {tokens[ws_spec.owner_alias]}"}
        listed = await client.get("/v1/workspaces", headers=owner_headers)
        listed.raise_for_status()
        existing = next(
            (w for w in listed.json().get("items", []) if w.get("slug") == ws_spec.slug),
            None,
        )
        if existing is None:
            created = await client.post(
                "/v1/workspaces",
                headers=owner_headers,
                json={"name": ws_spec.name, "slug": ws_spec.slug},
            )
            created.raise_for_status()
            ws_id = str(created.json()["id"])
        else:
            ws_id = str(existing["id"])
        ws_creds[ws_spec.slug] = {"id": ws_id, "slug": ws_spec.slug, "name": ws_spec.name}

        members_resp = await client.get(f"/v1/workspaces/{ws_id}/members", headers=owner_headers)
        members_resp.raise_for_status()
        member_roles = {
            str(m["user_id"]): str(m.get("role", ""))
            for m in members_resp.json().get("items", [])
        }
        for member in ws_spec.members:
            member_id = str(users_creds[member.alias]["id"])
            if member_id in member_roles:
                continue
            inv = await client.post(
                f"/v1/workspaces/{ws_id}/invitations",
                headers=owner_headers,
                json={"email": users_creds[member.alias]["email"], "role": member.role},
            )
            inv.raise_for_status()
            inv_token = inv.json()["token"]
            acc = await client.post(
                "/v1/workspaces/invitations/accept",
                headers={"Authorization": f"Bearer {tokens[member.alias]}"},
                json={"token": inv_token},
            )
            acc.raise_for_status()
            member_roles[member_id] = member.role

        roles_resp = await client.get(f"/v1/workspaces/{ws_id}/roles", headers=owner_headers)
        roles_resp.raise_for_status()
        existing_roles = {str(r["name"]) for r in roles_resp.json().get("items", [])}
        for role_spec in ws_spec.custom_roles:
            if role_spec.name not in existing_roles:
                cr = await client.post(
                    f"/v1/workspaces/{ws_id}/roles",
                    headers=owner_headers,
                    json={"name": role_spec.name, "permissions": role_spec.permissions},
                )
                cr.raise_for_status()
            for alias in role_spec.assigned_aliases:
                target_uid = str(users_creds[alias]["id"])
                if member_roles.get(target_uid) == role_spec.name:
                    continue
                asg = await client.post(
                    f"/v1/workspaces/{ws_id}/members/{target_uid}/roles",
                    headers=owner_headers,
                    json={"role": role_spec.name},
                )
                asg.raise_for_status()
                member_roles[target_uid] = role_spec.name


async def _ensure_service_accounts(
    client: httpx.AsyncClient,
    *,
    spec: DevSeedSpec,
    creds: dict[str, Any],
    tokens: dict[str, str],
) -> None:
    sa_creds: dict[str, Any] = creds.setdefault("service_accounts", {})
    ws_creds: dict[str, Any] = creds.get("workspaces", {})
    for sa_spec in spec.service_accounts:
        owner_headers = {"Authorization": f"Bearer {tokens[sa_spec.owner_alias]}"}
        listed = await client.get("/v1/service-accounts", headers=owner_headers)
        listed.raise_for_status()
        existing = next(
            (s for s in listed.json().get("items", []) if s.get("name") == sa_spec.name),
            None,
        )
        ws_id = ws_creds[sa_spec.workspace_slug]["id"] if sa_spec.workspace_slug else None
        if existing is None:
            created = await client.post(
                "/v1/service-accounts",
                headers=owner_headers,
                json={
                    "name": sa_spec.name,
                    "allowed_scopes": sa_spec.allowed_scopes,
                    "workspace_id": ws_id,
                },
            )
            created.raise_for_status()
            sa_id = str(created.json()["id"])
        else:
            sa_id = str(existing["id"])

        prev = sa_creds.get(sa_spec.name)
        if not (isinstance(prev, dict) and prev.get("api_key")):
            key_resp = await client.post(
                f"/v1/service-accounts/{sa_id}/api-keys",
                headers=owner_headers,
                json={"label": "dev-seed"},
            )
            key_resp.raise_for_status()
            sa_creds[sa_spec.name] = {
                "id": sa_id,
                "name": sa_spec.name,
                "allowed_scopes": sa_spec.allowed_scopes,
                "workspace_id": ws_id,
                "api_key": key_resp.json()["api_key"],
            }


async def _ensure_webhooks(
    client: httpx.AsyncClient,
    *,
    spec: DevSeedSpec,
    creds: dict[str, Any],
    admin_key: str,
    base_url: str,
) -> None:
    wh_creds: dict[str, Any] = creds.setdefault("webhooks", {})
    headers = {"X-Admin-Key": admin_key}
    listed = await client.get("/v1/admin/webhooks", headers=headers)
    listed.raise_for_status()
    existing_urls = {str(item["url"]) for item in listed.json().get("items", [])}
    for wh_spec in spec.webhooks:
        target_url = wh_spec.url.replace("http://localhost:8000", base_url.rstrip("/"))
        if target_url in existing_urls:
            continue
        created = await client.post(
            "/v1/admin/webhooks",
            headers=headers,
            json={"url": target_url, "event_types": wh_spec.event_types},
        )
        created.raise_for_status()
        data = created.json()
        wh_creds[target_url] = {
            "id": data["id"],
            "url": target_url,
            "signing_secret": data["signing_secret"],
        }


async def apply_dev_seed(
    client: httpx.AsyncClient,
    *,
    repo_root: Path,
    local_dir: Path,
    admin_key: str,
    seed_path: Path | None = None,
    base_url: str = "http://localhost:8000",
) -> dict[str, Any]:
    """Idempotently seed clients, users, workspaces, M2M accounts, and webhooks."""
    resolved_seed = seed_path if seed_path is not None else repo_root / "config" / "dev-seed.json"
    spec = load_dev_seed_spec(resolved_seed)
    creds_path = local_dir / "seed-credentials.json"
    creds = _load_or_init_creds(creds_path)

    clients_count = await _sync_clients(
        client, spec=spec, repo_root=repo_root, admin_key=admin_key
    )
    tokens = await _ensure_users(client, spec=spec, creds=creds)
    await _ensure_workspaces(client, spec=spec, creds=creds, tokens=tokens)
    await _ensure_service_accounts(client, spec=spec, creds=creds, tokens=tokens)
    await _ensure_webhooks(
        client, spec=spec, creds=creds, admin_key=admin_key, base_url=base_url
    )
    _save_creds(creds_path, creds)

    return {
        "seeded": True,
        "clients": clients_count,
        "users": len(creds.get("users", {})),
        "workspaces": len(creds.get("workspaces", {})),
        "service_accounts": len(creds.get("service_accounts", {})),
        "webhooks": len(creds.get("webhooks", {})),
        "credentials_file": str(creds_path),
    }
