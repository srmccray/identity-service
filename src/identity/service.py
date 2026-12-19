"""Application service for global user registration, password upgrade, and v1 migration."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.errors import ConflictError, NotFoundError, UnauthorizedError, ValidationDomainError
from identity.domain import (
    BCRYPT_PREFIXES,
    SUPPORTED_HASH_PREFIXES,
    LinkedIdentityDTO,
    PasswordHasher,
    UserProfileDTO,
    V1MigrationUserInput,
    ensure_utc_datetime,
    normalize_email,
)
from identity.models import LinkedIdentityModel, UserModel


class AuditPort(Protocol):
    """Port decoupling identity audit emission from concrete audit storage."""

    async def append_event(
        self,
        session: AsyncSession,
        *,
        event_type: str,
        actor_id: str | None = None,
        subject_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any: ...


def to_user_profile_dto(
    user: UserModel,
    linked_identities: Sequence[LinkedIdentityModel],
) -> UserProfileDTO:
    """Project a UserModel and its linked identities into a hash-free profile DTO."""
    return UserProfileDTO(
        id=user.id,
        email=user.email,
        email_verified=user.email_verified,
        has_password=bool(user.password_hash),
        is_active=user.is_active,
        linked_identities=[
            LinkedIdentityDTO(
                provider=item.provider,
                provider_subject=item.provider_subject,
                email=item.email,
                linked_at=ensure_utc_datetime(item.created_at),
            )
            for item in linked_identities
        ],
        created_at=ensure_utc_datetime(user.created_at),
        updated_at=ensure_utc_datetime(user.updated_at),
    )


def _canonical_uuid(raw_id: str) -> str:
    try:
        return str(uuid.UUID(raw_id))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationDomainError(f"Invalid user UUID: {raw_id!r}") from exc


def _validate_migration_hash(raw_hash: str | None) -> str | None:
    if raw_hash is None:
        return None
    if not isinstance(raw_hash, str) or not raw_hash.startswith(SUPPORTED_HASH_PREFIXES):
        raise ValidationDomainError(
            "Migrated hashed_password must be a valid bcrypt or Argon2 hash."
        )
    return raw_hash


class IdentityService:
    """Coordinates user lifecycle, dual Argon2id/bcrypt auth, and v1 migration."""

    def __init__(
        self,
        audit_service: AuditPort | None = None,
        password_hasher: PasswordHasher | None = None,
    ) -> None:
        self._audit = audit_service
        self._hasher = password_hasher if password_hasher is not None else PasswordHasher()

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

    async def register_user(
        self,
        session: AsyncSession,
        *,
        email: str,
        password: str,
    ) -> UserProfileDTO:
        """Register a global user with normalized email and Argon2id password hash."""
        try:
            normalized_email = normalize_email(email)
            password_hash = self._hasher.hash_password(password)
        except ValueError as exc:
            raise ValidationDomainError(str(exc)) from exc

        existing_stmt = select(UserModel.id).where(UserModel.email == normalized_email)
        if (await session.execute(existing_stmt)).scalar_one_or_none() is not None:
            raise ConflictError("An account with this email already exists.")

        now = datetime.now(timezone.utc)
        user = UserModel(
            id=str(uuid.uuid4()),
            email=normalized_email,
            email_verified=False,
            password_hash=password_hash,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(user)
        try:
            await session.flush()
        except IntegrityError as exc:
            raise ConflictError("An account with this email already exists.") from exc

        await self._emit_audit(
            session,
            event_type="user.registered",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"method": "password"},
        )
        return to_user_profile_dto(user, ())

    async def authenticate_password(
        self,
        session: AsyncSession,
        *,
        email: str,
        password: str,
    ) -> UserProfileDTO:
        """Verify user credentials, transparently upgrading bcrypt hashes to Argon2id."""
        try:
            normalized_email = normalize_email(email)
        except ValueError as exc:
            await self._emit_audit(
                session,
                event_type="auth.login_failed",
                actor_id=None,
                subject_id=None,
                metadata={"method": "password", "reason": "invalid_email"},
            )
            raise UnauthorizedError("Invalid email or password.") from exc

        stmt = (
            select(UserModel)
            .options(selectinload(UserModel.linked_identities))
            .where(UserModel.email == normalized_email)
        )
        user = (await session.execute(stmt)).scalar_one_or_none()

        if user is None or not user.is_active or not user.password_hash:
            await self._emit_audit(
                session,
                event_type="auth.login_failed",
                actor_id=user.id if user is not None else None,
                subject_id=user.id if user is not None else None,
                metadata={"method": "password", "reason": "invalid_credentials"},
            )
            await session.flush()
            raise UnauthorizedError("Invalid email or password.")

        previous_hash = user.password_hash
        verified, upgraded_hash = self._hasher.verify_and_check_upgrade(
            password,
            previous_hash,
        )
        if not verified:
            await self._emit_audit(
                session,
                event_type="auth.login_failed",
                actor_id=user.id,
                subject_id=user.id,
                metadata={"method": "password", "reason": "invalid_credentials"},
            )
            await session.flush()
            raise UnauthorizedError("Invalid email or password.")

        if upgraded_hash is not None:
            previous_algo = "bcrypt" if previous_hash.startswith(BCRYPT_PREFIXES) else "argon2id"
            user.password_hash = upgraded_hash
            user.updated_at = datetime.now(timezone.utc)
            await self._emit_audit(
                session,
                event_type="user.password_upgraded",
                actor_id=user.id,
                subject_id=user.id,
                metadata={"from": previous_algo, "to": "argon2id"},
            )

        await session.flush()
        return to_user_profile_dto(user, user.linked_identities)

    async def get_user_profile(
        self,
        session: AsyncSession,
        *,
        user_id: str,
    ) -> UserProfileDTO:
        """Fetch an active user profile and its linked identities."""
        stmt = (
            select(UserModel)
            .options(selectinload(UserModel.linked_identities))
            .where(UserModel.id == user_id)
        )
        user = (await session.execute(stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            raise NotFoundError("User account was not found.")
        return to_user_profile_dto(user, user.linked_identities)

    async def import_v1_users(
        self,
        session: AsyncSession,
        items: Sequence[V1MigrationUserInput],
    ) -> dict[str, int]:
        """Idempotently import movie-ranking v1 users preserving UUIDs and bcrypt hashes."""
        imported = 0
        skipped = 0
        seen_ids: set[str] = set()
        seen_emails: set[str] = set()
        seen_google_ids: set[str] = set()
        now = datetime.now(timezone.utc)

        for item in items:
            user_id = _canonical_uuid(item.id)
            try:
                normalized_email = normalize_email(item.email)
            except ValueError as exc:
                raise ValidationDomainError(str(exc)) from exc
            password_hash = _validate_migration_hash(item.hashed_password)
            google_id = item.google_id.strip() if item.google_id else None
            if google_id == "":
                google_id = None

            if (
                user_id in seen_ids
                or normalized_email in seen_emails
                or (google_id is not None and google_id in seen_google_ids)
            ):
                skipped += 1
                continue

            existing_user_stmt = select(UserModel.id).where(
                or_(UserModel.id == user_id, UserModel.email == normalized_email)
            )
            if (await session.execute(existing_user_stmt)).scalar_one_or_none() is not None:
                skipped += 1
                continue

            if google_id is not None:
                existing_link_stmt = select(LinkedIdentityModel.id).where(
                    LinkedIdentityModel.provider == "google",
                    LinkedIdentityModel.provider_subject == google_id,
                )
                if (await session.execute(existing_link_stmt)).scalar_one_or_none() is not None:
                    skipped += 1
                    continue

            user = UserModel(
                id=user_id,
                email=normalized_email,
                email_verified=item.email_verified,
                password_hash=password_hash,
                is_active=item.is_active,
                created_at=now,
                updated_at=now,
            )
            session.add(user)
            if google_id is not None:
                session.add(
                    LinkedIdentityModel(
                        id=str(uuid.uuid4()),
                        user_id=user_id,
                        provider="google",
                        provider_subject=google_id,
                        email=normalized_email,
                        created_at=now,
                    )
                )
                seen_google_ids.add(google_id)

            await session.flush()
            seen_ids.add(user_id)
            seen_emails.add(normalized_email)
            imported += 1

        await self._emit_audit(
            session,
            event_type="admin.users_migrated",
            actor_id=None,
            subject_id=None,
            metadata={"imported": imported, "skipped": skipped, "total": len(items)},
        )
        await session.flush()
        return {"imported": imported, "skipped": skipped}
