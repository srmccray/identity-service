"""Structural ports decoupling authn from identity and audit bounded contexts."""

from __future__ import annotations

from typing import Any, Protocol

from sqlalchemy.ext.asyncio import AsyncSession


class UserProfilePort(Protocol):
    """Minimal user profile contract consumed by authn services."""

    id: str
    email: str
    email_verified: bool
    has_password: bool
    is_active: bool


class IdentityPort(Protocol):
    """Port decoupling authn credential & profile lookups from identity implementation."""

    async def authenticate_password(
        self,
        session: AsyncSession,
        *,
        email: str,
        password: str,
    ) -> UserProfilePort: ...

    async def get_user_profile(
        self,
        session: AsyncSession,
        *,
        user_id: str,
    ) -> UserProfilePort: ...


class ExternalIdentityPort(Protocol):
    """Port decoupling authn social login/linking from identity persistence."""

    async def find_or_create_external_user(
        self,
        session: AsyncSession,
        *,
        provider: str,
        provider_subject: str,
        email: str,
        email_verified: bool,
    ) -> UserProfilePort: ...

    async def link_external_identity(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        provider: str,
        provider_subject: str,
        email: str,
    ) -> UserProfilePort: ...

    async def unlink_external_identity(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        provider: str,
    ) -> None: ...


class AuditPort(Protocol):
    """Port decoupling authn security event emission from audit storage."""

    async def append_event(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        actor_id: str | None = None,
        subject_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any: ...
