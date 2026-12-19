"""SQLAlchemy ORM models for workspace and application RBAC roles and bindings."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RbacRoleModel(Base):
    """Custom role definition scoped to a workspace or client application."""

    __tablename__ = "rbac_roles"
    __table_args__ = (
        UniqueConstraint("workspace_id", "client_id", "name", name="uq_rbac_roles_scope_name"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    workspace_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    client_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    permissions_json: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )


class RbacRoleBindingModel(Base):
    """Role assignment binding a user or service account within a workspace/app scope."""

    __tablename__ = "rbac_role_bindings"
    __table_args__ = (
        UniqueConstraint(
            "subject_id",
            "workspace_id",
            "client_id",
            "role_name",
            name="uq_rbac_bindings_subject_scope_role",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    subject_type: Mapped[str] = mapped_column(String(32), nullable=False, default="user")
    workspace_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=True, index=True
    )
    client_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utcnow
    )
