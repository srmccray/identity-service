"""Add service_accounts, service_account_api_keys, and workspace_oidc_providers tables.

Revision ID: 0008_authn_m2m_and_federation
Revises: 0007_authn_mfa_and_passkeys
Create Date: 2026-12-19 10:58:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008_authn_m2m_and_federation"
down_revision: str | Sequence[str] | None = "0007_authn_mfa_and_passkeys"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create M2M service account, API key, and workspace upstream OIDC federation tables."""
    op.create_table(
        "service_accounts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=True),
        sa.Column("allowed_scopes_json", sa.Text(), nullable=False),
        sa.Column("allowed_audiences_json", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_service_accounts_workspace_id", "service_accounts", ["workspace_id"], unique=False
    )

    op.create_table(
        "service_account_api_keys",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("service_account_id", sa.String(length=36), nullable=False),
        sa.Column("label", sa.String(length=128), nullable=False),
        sa.Column("key_prefix", sa.String(length=32), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["service_account_id"], ["service_accounts.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_prefix", name="uq_sa_api_keys_prefix"),
    )
    op.create_index(
        "ix_service_account_api_keys_service_account_id",
        "service_account_api_keys",
        ["service_account_id"],
        unique=False,
    )
    op.create_index(
        "ix_service_account_api_keys_key_prefix",
        "service_account_api_keys",
        ["key_prefix"],
        unique=True,
    )

    op.create_table(
        "workspace_oidc_providers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("workspace_id", sa.String(length=36), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("issuer_url", sa.String(length=512), nullable=False),
        sa.Column("client_id", sa.String(length=255), nullable=False),
        sa.Column("client_secret", sa.String(length=512), nullable=False),
        sa.Column("default_role", sa.String(length=64), nullable=False),
        sa.Column("allowed_domains_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["workspace_id"], ["workspaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_workspace_oidc_providers_workspace_id",
        "workspace_oidc_providers",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop workspace OIDC federation, API key, and service account tables."""
    op.drop_index(
        "ix_workspace_oidc_providers_workspace_id", table_name="workspace_oidc_providers"
    )
    op.drop_table("workspace_oidc_providers")
    op.drop_index(
        "ix_service_account_api_keys_key_prefix", table_name="service_account_api_keys"
    )
    op.drop_index(
        "ix_service_account_api_keys_service_account_id", table_name="service_account_api_keys"
    )
    op.drop_table("service_account_api_keys")
    op.drop_index("ix_service_accounts_workspace_id", table_name="service_accounts")
    op.drop_table("service_accounts")
