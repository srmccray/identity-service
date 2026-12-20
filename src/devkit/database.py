"""Local-first PostgreSQL 16 compose lifecycle and per-worktree database resolver."""

from __future__ import annotations

import asyncio
import hashlib
import re
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import asyncpg

DbMode = Literal["postgres", "sqlite", "custom"]

DEFAULT_DEV_PG_PORT = 54329
_PG_IDENT_RE = re.compile(r"^[a-z][a-z0-9_]{1,62}$")
_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9]+")


class DevEnvironmentError(RuntimeError):
    """Actionable error raised when the local sandbox environment cannot be prepared."""


@dataclass(frozen=True, slots=True)
class ResolvedDatabase:
    """Resolved database connection parameters for a local worktree sandbox."""

    mode: DbMode
    database_url: str
    database_url_unpooled: str
    db_name: str
    admin_url: str | None = None
    pg_port: int | None = None


def derive_worktree_db_name(worktree_root: Path) -> str:
    """Return a deterministic, collision-free PostgreSQL identifier for a worktree path."""
    resolved = str(worktree_root.resolve())
    digest = hashlib.sha256(resolved.encode("utf-8")).hexdigest()[:8]
    raw_slug = _SLUG_CLEAN_RE.sub("_", worktree_root.name.lower()).strip("_") or "main"
    prefix = "identity_dev_"
    max_slug_len = 48 - len(prefix) - 1 - len(digest)
    trimmed_slug = raw_slug[:max_slug_len].strip("_") or "wt"
    candidate = f"{prefix}{trimmed_slug}_{digest}"
    if not _PG_IDENT_RE.match(candidate):
        raise ValueError(f"Invalid derived database identifier: {candidate!r}")
    return candidate


def resolve_database_config(
    *,
    db_mode: Literal["postgres", "sqlite"] = "postgres",
    worktree_root: Path,
    pg_port: int = DEFAULT_DEV_PG_PORT,
    explicit_database_url: str = "",
) -> ResolvedDatabase:
    """Resolve database URLs for local Postgres 16 (default), SQLite, or explicit override."""
    custom_url = explicit_database_url.strip()
    if custom_url:
        return ResolvedDatabase(
            mode="custom",
            database_url=custom_url,
            database_url_unpooled=custom_url,
            db_name="custom",
        )
    if db_mode == "sqlite":
        db_file = (worktree_root / ".local" / "dev.db").resolve()
        sqlite_url = f"sqlite+aiosqlite:///{db_file}"
        return ResolvedDatabase(
            mode="sqlite",
            database_url=sqlite_url,
            database_url_unpooled=sqlite_url,
            db_name=str(db_file),
        )
    if db_mode != "postgres":
        raise ValueError(f"Unsupported db_mode {db_mode!r}; expected 'postgres' or 'sqlite'.")

    db_name = derive_worktree_db_name(worktree_root)
    url = f"postgresql+asyncpg://identity@127.0.0.1:{pg_port}/{db_name}"
    admin_url = f"postgresql://identity@127.0.0.1:{pg_port}/postgres"
    return ResolvedDatabase(
        mode="postgres",
        database_url=url,
        database_url_unpooled=url,
        db_name=db_name,
        admin_url=admin_url,
        pg_port=pg_port,
    )


def is_tcp_port_open(host: str, port: int, *, timeout: float = 0.5) -> bool:
    """Return True if a TCP listener accepts connections at host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def ensure_local_postgres_container(
    repo_root: Path,
    *,
    pg_port: int = DEFAULT_DEV_PG_PORT,
    compose_file: Path | None = None,
) -> None:
    """Start the local digest-pinned Postgres 16 compose service if not already reachable."""
    if is_tcp_port_open("127.0.0.1", pg_port):
        return
    target_compose = compose_file if compose_file is not None else repo_root / "compose.dev.yml"
    if not target_compose.is_file():
        raise DevEnvironmentError(f"Missing compose file: {target_compose}")

    env_override = None
    if pg_port != DEFAULT_DEV_PG_PORT:
        import os

        env_override = {**os.environ, "DEV_PG_PORT": str(pg_port)}

    proc = subprocess.run(
        ["docker", "compose", "-f", str(target_compose), "up", "-d", "--wait"],
        cwd=repo_root,
        env=env_override,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise DevEnvironmentError(
            "Local PostgreSQL 16 failed to start. Ensure the Docker daemon is running "
            "or pass '--db sqlite' for the offline SQLite fallback.\n"
            f"Details: {detail}"
        )


async def _ensure_db_async(admin_url: str, db_name: str) -> None:
    if not _PG_IDENT_RE.match(db_name):
        raise ValueError(f"Unsafe PostgreSQL database name: {db_name!r}")
    conn = await asyncpg.connect(admin_url)
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1",
            db_name,
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()


async def _drop_db_async(admin_url: str, db_name: str) -> None:
    if not _PG_IDENT_RE.match(db_name):
        raise ValueError(f"Unsafe PostgreSQL database name: {db_name!r}")
    conn = await asyncpg.connect(admin_url)
    try:
        await conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = $1 AND pid <> pg_backend_pid()",
            db_name,
        )
        await conn.execute(f'DROP DATABASE IF EXISTS "{db_name}"')
    finally:
        await conn.close()


def ensure_worktree_postgres_database(admin_url: str, db_name: str) -> None:
    """Create the isolated worktree PostgreSQL database if it does not yet exist."""
    asyncio.run(_ensure_db_async(admin_url, db_name))


def drop_worktree_postgres_database(admin_url: str, db_name: str) -> None:
    """Drop the isolated worktree PostgreSQL database if it exists."""
    asyncio.run(_drop_db_async(admin_url, db_name))
