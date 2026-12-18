"""Async SQLAlchemy 2.0 engine, session dependency, and readiness probe."""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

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


class Base(DeclarativeBase):
    """Shared declarative base for bounded-context SQLAlchemy models."""


def create_engine_and_sessionmaker(
    settings: Settings,
) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Build an async SQLAlchemy engine and session factory from runtime settings."""
    url = settings.database_url
    is_sqlite = url.startswith("sqlite")
    is_memory_sqlite = is_sqlite and ":memory:" in url

    engine_kwargs: dict[str, Any] = {
        "echo": settings.debug,
        "pool_pre_ping": not is_sqlite,
    }

    if is_memory_sqlite:
        engine_kwargs["poolclass"] = StaticPool
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        if is_sqlite:
            engine_kwargs["connect_args"] = {"check_same_thread": False}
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
