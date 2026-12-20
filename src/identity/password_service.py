"""Application service for password set/change, single-use reset, and account deletion."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol, TypeAlias, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.errors import (
    BadRequestError,
    NotFoundError,
    UnauthorizedError,
    ValidationDomainError,
)
from identity.domain import (
    PasswordHasher,
    UserProfileDTO,
    ensure_utc_datetime,
    normalize_email,
    validate_password_policy,
)
from identity.email_port import EmailSender, InMemoryEmailSender
from identity.models import LinkedIdentityModel, PasswordResetTokenModel, UserModel
from identity.service import to_user_profile_dto


class AuditOutboxPort(Protocol):
    """Port decoupling identity lifecycle events and webhook outbox from audit internals."""

    async def append_event(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        actor_id: str | None = None,
        subject_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any: ...

    async def enqueue_webhook(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        data: dict[str, Any],
        event_id: str | None = None,
    ) -> Any: ...


SessionRevocationPort: TypeAlias = Callable[[AsyncSession, str], Awaitable[None]]


def _hash_reset_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class PasswordLifecycleService:
    """Coordinates password management, single-use resets, and account deletion."""

    def __init__(
        self,
        audit_service: AuditOutboxPort | None = None,
        email_sender: EmailSender | None = None,
        password_hasher: PasswordHasher | None = None,
        revoke_sessions_fn: SessionRevocationPort | None = None,
    ) -> None:
        self._audit = audit_service
        self._email_sender: EmailSender = (
            email_sender if email_sender is not None else InMemoryEmailSender()
        )
        self._hasher = password_hasher if password_hasher is not None else PasswordHasher()
        self._revoke_sessions = revoke_sessions_fn

    async def _emit_audit(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        actor_id: str | None = None,
        subject_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        if self._audit is not None:
            await self._audit.append_event(
                session,
                event_type=event_type,
                actor_id=actor_id,
                subject_id=subject_id,
                metadata=metadata,
            )

    async def set_or_change_password(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        new_password: str,
        current_password: str | None = None,
    ) -> UserProfileDTO:
        """Set an initial password for OAuth-born accounts or change an existing password."""
        try:
            validate_password_policy(new_password)
        except ValueError as exc:
            raise ValidationDomainError(str(exc)) from exc

        stmt = (
            select(UserModel)
            .options(selectinload(UserModel.linked_identities))
            .where(UserModel.id == user_id)
        )
        user = (await session.execute(stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            raise NotFoundError("User account was not found.")

        existing_hash = user.password_hash
        had_password = bool(existing_hash)
        if had_password:
            assert existing_hash is not None
            if not current_password:
                raise UnauthorizedError("Current password is required.")
            verified, _ = self._hasher.verify_and_check_upgrade(
                current_password,
                existing_hash,
            )
            if not verified:
                raise UnauthorizedError("Current password is invalid.")

        user.password_hash = self._hasher.hash_password(new_password)
        user.updated_at = datetime.now(timezone.utc)
        await session.flush()

        if had_password and self._revoke_sessions is not None:
            await self._revoke_sessions(session, user.id)

        await self._emit_audit(
            session,
            event_type="user.password_changed" if had_password else "user.password_set",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"had_password": had_password},
        )
        if self._audit is not None:
            await self._audit.enqueue_webhook(
                session, event_type="user.updated", data={"user_id": user.id, "email": user.email}
            )
        await session.flush()
        return to_user_profile_dto(user, user.linked_identities)

    async def request_password_reset(
        self,
        session: AsyncSession,
        *,
        email: str,
        ttl_minutes: int = 30,
        now: datetime | None = None,
    ) -> None:
        """Issue a hashed single-use reset token without leaking account existence."""
        if ttl_minutes <= 0:
            raise ValidationDomainError("Password reset TTL must be positive.")
        try:
            normalized_email = normalize_email(email)
        except ValueError as exc:
            raise ValidationDomainError(str(exc)) from exc

        stmt = select(UserModel).where(UserModel.email == normalized_email)
        user = (await session.execute(stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            return None

        current_time = (
            ensure_utc_datetime(now) if now is not None else datetime.now(timezone.utc)
        )
        raw_token = secrets.token_urlsafe(32)
        token_hash = _hash_reset_token(raw_token)
        expires_at = current_time + timedelta(minutes=ttl_minutes)

        session.add(
            PasswordResetTokenModel(
                id=str(uuid.uuid4()),
                user_id=user.id,
                token_hash=token_hash,
                expires_at=expires_at,
                consumed_at=None,
                created_at=current_time,
            )
        )
        await session.flush()

        await self._email_sender.send_password_reset(
            to_email=user.email,
            reset_token=raw_token,
            expires_in_minutes=ttl_minutes,
        )
        await self._emit_audit(
            session,
            event_type="user.password_reset_requested",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"expires_in_minutes": ttl_minutes},
        )
        await session.flush()
        return None

    async def confirm_password_reset(
        self,
        session: AsyncSession,
        *,
        token: str,
        new_password: str,
        now: datetime | None = None,
    ) -> None:
        """Consume a valid single-use reset token once and set a fresh Argon2id password."""
        try:
            validate_password_policy(new_password)
        except ValueError as exc:
            raise ValidationDomainError(str(exc)) from exc

        if not isinstance(token, str) or not token:
            raise BadRequestError("Invalid, expired, or already used password reset token.")

        current_time = (
            ensure_utc_datetime(now) if now is not None else datetime.now(timezone.utc)
        )
        token_hash = _hash_reset_token(token)
        stmt = select(PasswordResetTokenModel).where(
            PasswordResetTokenModel.token_hash == token_hash
        )
        reset_row = (await session.execute(stmt)).scalar_one_or_none()
        if (
            reset_row is None
            or reset_row.consumed_at is not None
            or ensure_utc_datetime(reset_row.expires_at) <= current_time
        ):
            raise BadRequestError("Invalid, expired, or already used password reset token.")

        user_stmt = select(UserModel).where(UserModel.id == reset_row.user_id)
        user = (await session.execute(user_stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            raise BadRequestError("Invalid, expired, or already used password reset token.")

        consume_stmt = (
            update(PasswordResetTokenModel)
            .where(
                PasswordResetTokenModel.id == reset_row.id,
                PasswordResetTokenModel.consumed_at.is_(None),
            )
            .values(consumed_at=current_time)
        )
        result = cast(CursorResult[Any], await session.execute(consume_stmt))
        if result.rowcount != 1:
            raise BadRequestError("Invalid, expired, or already used password reset token.")

        user.password_hash = self._hasher.hash_password(new_password)
        user.updated_at = current_time
        await session.flush()

        if self._revoke_sessions is not None:
            await self._revoke_sessions(session, user.id)

        await self._emit_audit(
            session,
            event_type="user.password_reset_confirmed",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"token_id": reset_row.id},
        )
        await session.flush()

    async def delete_user_account(
        self,
        session: AsyncSession,
        *,
        user_id: str,
    ) -> None:
        """Delete an active user's credentials, revoke sessions, audit, and enqueue webhook."""
        stmt = select(UserModel).where(UserModel.id == user_id)
        user = (await session.execute(stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            raise NotFoundError("User account was not found.")

        if self._revoke_sessions is not None:
            await self._revoke_sessions(session, user_id)

        await session.execute(
            delete(PasswordResetTokenModel).where(PasswordResetTokenModel.user_id == user_id)
        )
        await session.execute(
            delete(LinkedIdentityModel).where(LinkedIdentityModel.user_id == user_id)
        )
        await session.execute(
            delete(UserModel).where(UserModel.id == user_id)
        )
        await session.flush()

        await self._emit_audit(
            session,
            event_type="user.deleted",
            actor_id=user_id,
            subject_id=user_id,
            metadata={"source": "self_service"},
        )
        if self._audit is not None:
            await self._audit.enqueue_webhook(
                session,
                event_type="user.deleted",
                data={"user_id": user_id, "sub": user_id},
            )
        await session.flush()
