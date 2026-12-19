"""Application service for external OAuth/OIDC identity linking and safe unlinking."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.errors import ConflictError, NotFoundError, ValidationDomainError
from identity.domain import UserProfileDTO, normalize_email
from identity.models import LinkedIdentityModel, UserModel
from identity.service import AuditPort, to_user_profile_dto


class ExternalIdentityService:
    """Manages external provider account provisioning, linking, and lockout-safe unlinking."""

    def __init__(self, audit_service: AuditPort | None = None) -> None:
        self._audit = audit_service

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

    async def _load_user_with_identities(
        self, session: AsyncSession, user_id: str
    ) -> UserModel:
        stmt = (
            select(UserModel)
            .options(selectinload(UserModel.linked_identities))
            .where(UserModel.id == user_id)
        )
        user = (await session.execute(stmt)).scalar_one_or_none()
        if user is None or not user.is_active:
            raise NotFoundError("User account was not found.")
        return user

    async def find_or_create_external_user(
        self,
        session: AsyncSession,
        *,
        provider: str,
        provider_subject: str,
        email: str,
        email_verified: bool,
    ) -> UserProfileDTO:
        """Resolve user by external subject, link verified email match, or provision new user."""
        if not email_verified:
            raise ValidationDomainError("External identity email must be verified.")
        try:
            normalized_email = normalize_email(email)
        except ValueError as exc:
            raise ValidationDomainError(str(exc)) from exc

        existing_link = (
            await session.execute(
                select(LinkedIdentityModel).where(
                    LinkedIdentityModel.provider == provider,
                    LinkedIdentityModel.provider_subject == provider_subject,
                )
            )
        ).scalar_one_or_none()

        now = datetime.now(timezone.utc)
        if existing_link is not None:
            user = await self._load_user_with_identities(session, existing_link.user_id)
            return to_user_profile_dto(user, user.linked_identities)

        user_by_email = (
            await session.execute(
                select(UserModel)
                .options(selectinload(UserModel.linked_identities))
                .where(UserModel.email == normalized_email)
            )
        ).scalar_one_or_none()

        if user_by_email is not None:
            if not user_by_email.is_active:
                raise NotFoundError("User account was not found.")
            if not user_by_email.email_verified:
                user_by_email.email_verified = True
                user_by_email.updated_at = now
            new_link = LinkedIdentityModel(
                id=str(uuid.uuid4()),
                user_id=user_by_email.id,
                provider=provider,
                provider_subject=provider_subject,
                email=normalized_email,
                created_at=now,
            )
            session.add(new_link)
            await session.flush()
            await self._emit_audit(
                session,
                event_type="user.identity_linked",
                actor_id=user_by_email.id,
                subject_id=user_by_email.id,
                metadata={"provider": provider, "mode": "verified_email_match"},
            )
            refreshed = await self._load_user_with_identities(session, user_by_email.id)
            return to_user_profile_dto(refreshed, refreshed.linked_identities)

        new_user = UserModel(
            id=str(uuid.uuid4()),
            email=normalized_email,
            email_verified=True,
            password_hash=None,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        new_link = LinkedIdentityModel(
            id=str(uuid.uuid4()),
            user_id=new_user.id,
            provider=provider,
            provider_subject=provider_subject,
            email=normalized_email,
            created_at=now,
        )
        session.add(new_user)
        session.add(new_link)
        await session.flush()
        await self._emit_audit(
            session,
            event_type="user.registered",
            actor_id=new_user.id,
            subject_id=new_user.id,
            metadata={"provider": provider},
        )
        await self._emit_audit(
            session,
            event_type="user.identity_linked",
            actor_id=new_user.id,
            subject_id=new_user.id,
            metadata={"provider": provider, "mode": "signup"},
        )
        refreshed = await self._load_user_with_identities(session, new_user.id)
        return to_user_profile_dto(refreshed, refreshed.linked_identities)

    async def link_external_identity(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        provider: str,
        provider_subject: str,
        email: str,
    ) -> UserProfileDTO:
        """Explicitly link an external identity to an authenticated user account."""
        user = await self._load_user_with_identities(session, user_id)
        normalized_email = normalize_email(email)

        existing_subject = (
            await session.execute(
                select(LinkedIdentityModel).where(
                    LinkedIdentityModel.provider == provider,
                    LinkedIdentityModel.provider_subject == provider_subject,
                )
            )
        ).scalar_one_or_none()
        if existing_subject is not None:
            if existing_subject.user_id != user_id:
                raise ConflictError("already_linked_other")
            return to_user_profile_dto(user, user.linked_identities)

        for linked in user.linked_identities:
            if linked.provider == provider:
                raise ConflictError(f"Provider '{provider}' is already linked to this account.")

        now = datetime.now(timezone.utc)
        session.add(
            LinkedIdentityModel(
                id=str(uuid.uuid4()),
                user_id=user.id,
                provider=provider,
                provider_subject=provider_subject,
                email=normalized_email,
                created_at=now,
            )
        )
        await session.flush()
        await self._emit_audit(
            session,
            event_type="user.identity_linked",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"provider": provider, "mode": "explicit_link"},
        )
        refreshed = await self._load_user_with_identities(session, user.id)
        return to_user_profile_dto(refreshed, refreshed.linked_identities)

    async def unlink_external_identity(
        self,
        session: AsyncSession,
        *,
        user_id: str,
        provider: str,
    ) -> None:
        """Unlink an external identity while blocking removal of the user's sole login factor."""
        user = await self._load_user_with_identities(session, user_id)
        target = next((item for item in user.linked_identities if item.provider == provider), None)
        if target is None:
            raise NotFoundError(f"Provider '{provider}' is not linked to this account.")

        remaining = [item for item in user.linked_identities if item.provider != provider]
        if not user.password_hash and len(remaining) == 0:
            raise ConflictError(
                "Cannot unlink your sole remaining login method; set a password first."
            )

        await session.execute(
            delete(LinkedIdentityModel).where(LinkedIdentityModel.id == target.id)
        )
        await session.flush()
        await self._emit_audit(
            session,
            event_type="user.identity_unlinked",
            actor_id=user.id,
            subject_id=user.id,
            metadata={"provider": provider},
        )
