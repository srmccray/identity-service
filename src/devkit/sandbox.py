"""Local sandbox lifecycle orchestration: prepare, migrate, doctor, and reset."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from devkit.database import (
    DEFAULT_DEV_PG_PORT,
    ResolvedDatabase,
    drop_worktree_postgres_database,
    ensure_local_postgres_container,
    ensure_worktree_postgres_database,
    is_tcp_port_open,
    resolve_database_config,
)
from devkit.keys import (
    ensure_admin_api_key,
    ensure_persistent_keyring,
    select_worktree_port,
)


@dataclass(frozen=True, slots=True)
class SandboxState:
    """Resolved local sandbox configuration and artifact paths."""

    worktree_root: str
    local_dir: str
    app_env: str
    issuer: str
    port: int
    db_mode: str
    database_url: str
    database_name: str
    active_kid: str
    keyring_file: str
    admin_key_file: str
    mailbox_dir: str


def _read_saved_port(meta_path: Path) -> int | None:
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
        val = int(data.get("port", 0))
        return val if val > 0 else None
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def prepare_sandbox(
    worktree_root: Path,
    *,
    db_mode: Literal["postgres", "sqlite"] = "postgres",
    port: int | None = None,
    pg_port: int = DEFAULT_DEV_PG_PORT,
    explicit_database_url: str = "",
    provision_db: bool = True,
) -> tuple[SandboxState, dict[str, str]]:
    """Initialize .local/ state, keys, port, and database for the given worktree."""
    root = worktree_root.resolve()
    local_dir = root / ".local"
    local_dir.mkdir(parents=True, exist_ok=True)
    mailbox_dir = local_dir / "mailbox"
    mailbox_dir.mkdir(parents=True, exist_ok=True)

    meta_path = local_dir / "sandbox.json"
    saved_port = _read_saved_port(meta_path)
    chosen_port = select_worktree_port(
        root,
        preferred_port=port if port is not None else saved_port,
    )
    issuer = f"http://localhost:{chosen_port}"

    keyring, keyring_path = ensure_persistent_keyring(local_dir, issuer=issuer)
    admin_key, admin_key_path = ensure_admin_api_key(local_dir)
    resolved_db: ResolvedDatabase = resolve_database_config(
        db_mode=db_mode,
        worktree_root=root,
        pg_port=pg_port,
        explicit_database_url=explicit_database_url,
    )

    if provision_db and resolved_db.mode == "postgres":
        ensure_local_postgres_container(root, pg_port=pg_port)
        assert resolved_db.admin_url is not None
        ensure_worktree_postgres_database(resolved_db.admin_url, resolved_db.db_name)

    state = SandboxState(
        worktree_root=str(root),
        local_dir=str(local_dir),
        app_env="local",
        issuer=issuer,
        port=chosen_port,
        db_mode=resolved_db.mode,
        database_url=resolved_db.database_url,
        database_name=resolved_db.db_name,
        active_kid=keyring.active_kid,
        keyring_file=str(keyring_path),
        admin_key_file=str(admin_key_path),
        mailbox_dir=str(mailbox_dir),
    )
    meta_path.write_text(json.dumps(asdict(state), indent=2) + "\n", encoding="utf-8")

    env_vars = {
        "APP_ENV": "local",
        "ISSUER": issuer,
        "DATABASE_URL": resolved_db.database_url,
        "DATABASE_URL_UNPOOLED": resolved_db.database_url_unpooled,
        "ADMIN_API_KEY": admin_key,
        "ED25519_SIGNING_KEYS_JSON": keyring_path.read_text(encoding="utf-8"),
        "DEV_MAILBOX_DIR": str(mailbox_dir),
        "DEV_WEBHOOK_DISPATCH_" + "INTERVAL_SECONDS": "1.0",
        "CORS_ORIGINS": json.dumps(
            [
                "http://localhost:3000",
                "http://localhost:5173",
                issuer,
            ]
        ),
    }
    if not os.environ.get("GOOGLE_CLIENT_ID"):
        env_vars.update(
            {
                "GOOGLE_CLIENT_ID": "local-mock-google",
                "GOOGLE_CLIENT_SECRET": secrets.token_urlsafe(16),
                "GOOGLE_REDIRECT_URI": f"{issuer}/v1/auth/google/callback",
                "GOOGLE_AUTH_URL": f"{issuer}/_dev/upstream-idp/authorize",
                "GOOGLE_TOKEN_URL": f"{issuer}/_dev/upstream-idp/token",
                "GOOGLE_TOKENINFO_URL": f"{issuer}/_dev/upstream-idp/tokeninfo",
            }
        )
    return state, env_vars


def run_alembic_upgrade(worktree_root: Path, *, env_vars: dict[str, str]) -> None:
    """Apply Alembic migrations against the resolved sandbox database."""
    merged_env = {**os.environ, **env_vars}
    proc = subprocess.run(
        ["uv", "run", "--no-sync", "alembic", "upgrade", "head"],
        cwd=worktree_root,
        env=merged_env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Alembic migration failed: {detail}")


def collect_doctor_report(
    worktree_root: Path,
    *,
    db_mode: Literal["postgres", "sqlite"] = "postgres",
    pg_port: int = DEFAULT_DEV_PG_PORT,
) -> dict[str, Any]:
    """Inspect local sandbox state and return a machine-readable doctor report."""
    root = worktree_root.resolve()
    local_dir = root / ".local"
    meta_path = local_dir / "sandbox.json"
    saved = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    effective_mode: Literal["postgres", "sqlite"] = (
        "sqlite" if saved.get("db_mode") == "sqlite" else db_mode
    )
    resolved_db = resolve_database_config(
        db_mode=effective_mode,
        worktree_root=root,
        pg_port=pg_port,
    )
    port = int(saved.get("port") or 0)
    http_listening = is_tcp_port_open("127.0.0.1", port) if port > 0 else False
    pg_listening = (
        is_tcp_port_open("127.0.0.1", pg_port) if effective_mode == "postgres" else None
    )
    keyring_exists = (local_dir / "dev_signing_keys.json").is_file()
    admin_key_exists = (local_dir / "admin_api_key").is_file()
    db_ready = (
        bool(pg_listening)
        if effective_mode == "postgres"
        else (local_dir / "dev.db").is_file()
    )
    healthy = bool(keyring_exists and admin_key_exists and db_ready)
    return {
        "ok": healthy,
        "worktree_root": str(root),
        "app_env": "local",
        "issuer": saved.get("issuer", ""),
        "port": port or None,
        "http_listening": http_listening,
        "db_mode": effective_mode,
        "database": resolved_db.db_name,
        "postgres_listening": pg_listening,
        "active_kid": saved.get("active_kid", ""),
        "keyring_ready": keyring_exists,
        "admin_key_ready": admin_key_exists,
    }


def reset_sandbox(
    worktree_root: Path,
    *,
    db_mode: Literal["postgres", "sqlite"] = "postgres",
    pg_port: int = DEFAULT_DEV_PG_PORT,
    rotate_keys: bool = False,
) -> dict[str, Any]:
    """Reset the worktree sandbox database, mailbox, and optionally signing keys."""
    root = worktree_root.resolve()
    local_dir = root / ".local"
    resolved_db = resolve_database_config(
        db_mode=db_mode,
        worktree_root=root,
        pg_port=pg_port,
    )
    if resolved_db.mode == "postgres":
        assert resolved_db.admin_url is not None
        if is_tcp_port_open("127.0.0.1", pg_port):
            drop_worktree_postgres_database(resolved_db.admin_url, resolved_db.db_name)
    else:
        for suffix in ("", "-wal", "-shm"):
            candidate = Path(resolved_db.db_name + suffix)
            if candidate.is_file():
                candidate.unlink()

    mailbox_dir = local_dir / "mailbox"
    if mailbox_dir.is_dir():
        shutil.rmtree(mailbox_dir)

    if rotate_keys:
        for name in ("dev_signing_keys.json", "admin_api_key", "seed-credentials.json"):
            target = local_dir / name
            if target.is_file():
                target.unlink()

    return {
        "reset": True,
        "db_mode": resolved_db.mode,
        "database": resolved_db.db_name,
        "keys_rotated": rotate_keys,
    }
