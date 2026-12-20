"""Command handlers for scripts/dev.py keeping CLI entrypoint concise (<200 lines)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

import httpx

from devkit.keys import ensure_admin_api_key, ensure_persistent_keyring
from devkit.mailbox import clear_mailbox, read_mailbox_messages
from devkit.sandbox import prepare_sandbox, run_alembic_upgrade
from devkit.seeder import apply_dev_seed
from devkit.tokens import (
    load_seed_credentials,
    mint_dev_token,
    resolve_user_seed_record,
)
from devkit.webhooks import read_delivery_records


def emit_output(payload: Any, *, as_json: bool) -> None:
    """Write CLI output as JSON or key-value lines."""
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2) + "\n")
        return
    if isinstance(payload, dict):
        for key, value in payload.items():
            sys.stdout.write(f"{key}: {value}\n")
    else:
        sys.stdout.write(f"{payload}\n")


def cmd_up(
    args: argparse.Namespace,
    *,
    seed_runner: Callable[[Path, dict[str, str], str], Coroutine[Any, Any, dict[str, Any]]] | None = None,
) -> int:
    """Prepare sandbox, migrate, seed, and optionally run uvicorn."""
    worktree = Path(args.worktree).resolve()
    state, env_vars = prepare_sandbox(
        worktree,
        db_mode=args.db,
        port=args.port,
        pg_port=args.pg_port,
        explicit_database_url=args.database_url or "",
        provision_db=not args.skip_db_provision,
    )
    if not args.skip_migrations:
        run_alembic_upgrade(worktree, env_vars=env_vars)

    seed_summary: dict[str, Any] | None = None
    if not args.no_seed and not args.skip_migrations and seed_runner is not None:
        seed_summary = asyncio.run(seed_runner(worktree, env_vars, state.issuer))

    summary = {
        "status": "ready",
        "app_env": state.app_env,
        "issuer": state.issuer,
        "port": state.port,
        "db_mode": state.db_mode,
        "database": state.database_name,
        "active_kid": state.active_kid,
        "keyring_file": state.keyring_file,
        "admin_key_file": state.admin_key_file,
        "seeded": bool(seed_summary),
    }
    emit_output(summary, as_json=args.json)
    if args.check_only:
        return 0

    os.environ.update(env_vars)
    import uvicorn

    uvicorn.run(
        "composition.app:app",
        app_dir=str(worktree / "src"),
        host="127.0.0.1",
        port=state.port,
        reload=not args.no_reload,
    )
    return 0


def cmd_seed(args: argparse.Namespace) -> int:
    """Apply declarative dev seed against a running sandbox."""
    worktree = Path(args.worktree).resolve()
    local_dir = worktree / ".local"
    admin_key, _ = ensure_admin_api_key(local_dir)
    seed_file = Path(args.config) if args.config else None

    async def _run() -> dict[str, Any]:
        async with httpx.AsyncClient(base_url=args.base_url.rstrip("/"), timeout=15.0) as cli:
            return await apply_dev_seed(
                cli,
                repo_root=worktree,
                local_dir=local_dir,
                admin_key=admin_key,
                seed_path=seed_file,
                base_url=args.base_url,
            )

    emit_output(asyncio.run(_run()), as_json=args.json)
    return 0


def cmd_token(args: argparse.Namespace) -> int:
    """Mint a local user, workspace, or M2M token."""
    worktree = Path(args.worktree).resolve()
    local_dir = worktree / ".local"
    creds = load_seed_credentials(local_dir)
    if args.m2m:
        sa = (creds.get("service_accounts") or {}).get(args.m2m)
        if not isinstance(sa, dict) or not sa.get("api_key"):
            raise RuntimeError(f"Seeded service account {args.m2m!r} not found.")
        with httpx.Client(base_url=args.base_url.rstrip("/"), timeout=15.0) as cli:
            resp = cli.post(
                "/v1/auth/m2m/token",
                json={"api_key": sa["api_key"], "scope": args.scope, "audience": args.client},
            )
            resp.raise_for_status()
            emit_output(resp.json(), as_json=args.json)
        return 0

    meta_file = local_dir / "sandbox.json"
    issuer = (
        json.loads(meta_file.read_text(encoding="utf-8")).get("issuer", "http://localhost:8000")
        if meta_file.is_file()
        else "http://localhost:8000"
    )
    keyring, _ = ensure_persistent_keyring(local_dir, issuer=issuer)
    record = resolve_user_seed_record(creds, args.user)
    sub = str(record["id"]) if record else args.user
    email = str(record["email"]) if record else None
    ws_id = None
    if args.workspace:
        ws_rec = (creds.get("workspaces") or {}).get(args.workspace)
        ws_id = str(ws_rec["id"]) if isinstance(ws_rec, dict) else args.workspace
    res = mint_dev_token(
        keyring,
        sub=sub,
        aud=args.client,
        email=email,
        scopes=args.scope.split() if args.scope else ("openid", "profile", "email"),
        workspace_id=ws_id,
        ws_role=args.ws_role,
        perms=args.perm or (),
        ttl_seconds=args.ttl,
    )
    emit_output(res, as_json=args.json)
    return 0


def cmd_mail(args: argparse.Namespace) -> int:
    """Inspect or clear the local dev mailbox."""
    mailbox_dir = Path(args.worktree).resolve() / ".local" / "mailbox"
    if args.clear:
        emit_output({"cleared": clear_mailbox(mailbox_dir)}, as_json=args.json)
        return 0
    messages = read_mailbox_messages(mailbox_dir)
    if args.latest:
        if not messages:
            raise RuntimeError("Dev mailbox is empty.")
        emit_output(messages[-1], as_json=args.json)
        return 0
    emit_output({"items": messages, "count": len(messages)}, as_json=args.json)
    return 0


def cmd_webhooks(args: argparse.Namespace) -> int:
    """Tail local webhook delivery and echo records."""
    log_path = Path(args.worktree).resolve() / ".local" / "webhooks.jsonl"
    items = read_delivery_records(log_path, limit=args.limit)
    emit_output({"items": items, "count": len(items)}, as_json=args.json)
    return 0
