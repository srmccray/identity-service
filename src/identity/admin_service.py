"""Admin user search, disable/enable lifecycle, and emergency session containment."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.errors import NotFoundError
from identity.domain import UserProfileDTO
from identity.models import UserModel
from identity.service import to_user_profile_dto


async def list_admin_users(
    session: AsyncSession,
    *,
    search: str | None = None,
    is_active: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UserProfileDTO], int]:
    """Return paginated hash-free user profiles filtered by email substring and active status."""
    filters = []
    if search is not None and search.strip():
        needle = f"%{search.strip().lower()}%"
        filters.append(func.lower(UserModel.email).like(needle))
    if is_active is not None:
        filters.append(UserModel.is_active.is_(bool(is_active)))

    count_stmt = select(func.count()).select_from(UserModel).where(*filters)
    total = int((await session.execute(count_stmt)).scalar_one())

    stmt = (
        select(UserModel)
        .options(selectinload(UserModel.linked_identities))
        .where(*filters)
        .order_by(UserModel.created_at.desc(), UserModel.id.asc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await session.execute(stmt)).scalars().all()
    return [to_user_profile_dto(row, row.linked_identities) for row in rows], total


async def set_user_active_status(
    session: AsyncSession,
    *,
    user_id: str,
    is_active: bool,
    audit_service: Any | None = None,
) -> UserProfileDTO:
    """Enable or disable a user account using existing users.is_active (no migration)."""
    stmt = (
        select(UserModel)
        .options(selectinload(UserModel.linked_identities))
        .where(UserModel.id == user_id)
    )
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise NotFoundError("User account was not found.")
    user.is_active = bool(is_active)
    user.updated_at = datetime.now(timezone.utc)
    await session.flush()
    if audit_service is not None:
        await audit_service.append_event(
            session,
            event_type="admin.user_enabled" if is_active else "admin.user_disabled",
            subject_id=user.id,
            metadata={"email": user.email, "is_active": user.is_active},
        )
        if hasattr(audit_service, "enqueue_webhook"):
            await audit_service.enqueue_webhook(
                session,
                event_type="user.updated",
                data={"user_id": user.id, "email": user.email, "is_active": user.is_active},
            )
    return to_user_profile_dto(user, user.linked_identities)


async def ensure_user_exists(session: AsyncSession, *, user_id: str) -> UserModel:
    """Return UserModel for user_id or raise NotFoundError."""
    user = await session.get(UserModel, user_id)
    if user is None:
        raise NotFoundError("User account was not found.")
    return user
