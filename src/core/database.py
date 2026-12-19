"""Async SQLAlchemy 2.0 engine, session dependency, and readiness probe."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import Request
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool, StaticPool

from core.config import Settings


_SSL_REQUIRE_MODES = frozenset({"require", "verify-ca", "verify-full", "prefer"})
_ASYNC_PG_STRIP_PARAMS = frozenset({"sslmode", "channel_binding"})


class Base(DeclarativeBase):
    """Shared declarative base for bounded-context SQLAlchemy models."""


def prepare_async_database_url(raw_url: str) -> tuple[str, dict[str, Any]]:
    """Normalize libpq/Neon Postgres URLs for asyncpg and return SQLAlchemy connect_args."""
    url = raw_url.strip()
    if url.startswith("sqlite"):
        return url, {"check_same_thread": False}

    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"

    connect_args: dict[str, Any] = {}
    kept_params: list[tuple[str, str]] = []
    for key, val in parse_qsl(parts.query, keep_blank_values=True):
        lowered = key.lower()
        if lowered == "sslmode" and val.lower() in _SSL_REQUIRE_MODES:
            connect_args["ssl"] = True
            continue
        if lowered in _ASYNC_PG_STRIP_PARAMS:
            continue
        kept_params.append((key, val))

    normalized = urlunsplit(
        (scheme, parts.netloc, parts.path, urlencode(kept_params), parts.fragment)
    )
    return normalized, connect_args


def create_engine_and_sessionmaker(
    settings: Settings,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Build an async SQLAlchemy engine and session factory from runtime settings."""
    url, connect_args = prepare_async_database_url(settings.database_url)
    is_sqlite = url.startswith("sqlite")
    is_memory_sqlite = is_sqlite and ":memory:" in url

    engine_kwargs: dict[str, Any] = {
        "echo": settings.debug,
        "pool_pre_ping": not is_sqlite,
    }

    if is_memory_sqlite:
        engine_kwargs["poolclass"] = StaticPool
        engine_kwargs["connect_args"] = connect_args
    else:
        if connect_args:
            engine_kwargs["connect_args"] = connect_args
        if settings.use_null_pool:
            engine_kwargs["poolclass"] = NullPool

    engine = create_async_engine(url, **engine_kwargs)
    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    return engine, session_factory


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield an async database session bound to application state."""
    session_factory: async_sessionmaker[AsyncSession] = request.app.state.sessionmaker
    async with session_factory() as session:
        yield session


async def check_db_ready(session: AsyncSession) -> bool:
    """Execute a lightweight connectivity probe against the configured database."""
    try:
        await session.execute(text("SELECT 1"))
    except Exception:
        return False
    return True
