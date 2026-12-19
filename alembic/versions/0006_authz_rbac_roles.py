"""Add rbac_roles and rbac_role_bindings tables.

Revision ID: 0006_authz_rbac_roles
Revises: 0005_tenants_workspaces
Create Date: 2026-12-19 10:45:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006_authz_rbac_roles"
down_revision: str | Sequence[str] | None = "0005_tenants_workspaces"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create workspace and application RBAC role definition and binding tables."""
    op.create_table(
        "rbac_roles",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=True),
        sa.Column("client_id", sa.String(length=128), nullable=True),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("permissions_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "workspace_id",
            "client_id",
            "name",
            name="uq_rbac_roles_scope_name",
        ),
    )
    op.create_index("ix_rbac_roles_workspace_id", "rbac_roles", ["workspace_id"], unique=False)
    op.create_index("ix_rbac_roles_client_id", "rbac_roles", ["client_id"], unique=False)

    op.create_table(
        "rbac_role_bindings",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=32), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=True),
        sa.Column("client_id", sa.String(length=128), nullable=True),
        sa.Column("role_name", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "subject_id",
            "workspace_id",
            "client_id",
            "role_name",
            name="uq_rbac_bindings_subject_scope_role",
        ),
    )
    op.create_index(
        "ix_rbac_role_bindings_subject_id",
        "rbac_role_bindings",
        ["subject_id"],
        unique=False,
    )
    op.create_index(
        "ix_rbac_role_bindings_workspace_id",
        "rbac_role_bindings",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop RBAC role binding and role definition tables."""
    op.drop_index("ix_rbac_role_bindings_workspace_id", table_name="rbac_role_bindings")
    op.drop_index("ix_rbac_role_bindings_subject_id", table_name="rbac_role_bindings")
    op.drop_table("rbac_role_bindings")

    op.drop_index("ix_rbac_roles_client_id", table_name="rbac_roles")
    op.drop_index("ix_rbac_roles_workspace_id", table_name="rbac_roles")
    op.drop_table("rbac_roles")
