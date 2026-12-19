"""Async Alembic migration environment wired to Settings and core Base metadata."""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

import audit.models  # noqa: F401
import authn.models  # noqa: F401
import authn.models_m2  # noqa: F401
import authz.models  # noqa: F401
import identity.models  # noqa: F401
import tenants.models  # noqa: F401
from alembic import context
from core.config import Settings
from core.database import Base, prepare_async_database_url

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    configured = (config.get_main_option("sqlalchemy.url") or "").strip()
    if configured:
        return configured
    env_unpooled = os.environ.get("DATABASE_URL_UNPOOLED", "").strip()
    if env_unpooled:
        return env_unpooled
    env_db = os.environ.get("DATABASE_URL", "").strip()
    if env_db:
        return env_db
    settings = Settings()
    return settings.database_url_unpooled.strip() or settings.database_url


def run_migrations_offline() -> None:
    """Run migrations in offline mode without creating a live DB engine."""
    context.configure(
        url=_resolve_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Configure Alembic context and execute migrations against a sync connection."""
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run online migrations using an async SQLAlchemy NullPool engine."""
    clean_url, connect_args = prepare_async_database_url(_resolve_database_url())
    connectable = create_async_engine(
        clean_url,
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in online mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
