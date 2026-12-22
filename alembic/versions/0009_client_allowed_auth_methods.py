"""Add allowed_auth_methods_json to oauth_clients.

Revision ID: 0009_client_allowed_auth_methods
Revises: 0008_authn_m2m_and_federation
Create Date: 2026-12-21 21:15:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_client_allowed_auth_methods"
down_revision: str | Sequence[str] | None = "0008_authn_m2m_and_federation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add allowed_auth_methods_json column to oauth_clients."""
    op.add_column(
        "oauth_clients",
        sa.Column(
            "allowed_auth_methods_json",
            sa.Text(),
            nullable=False,
            server_default='["password", "google", "passkey"]',
        ),
    )


def downgrade() -> None:
    """Drop allowed_auth_methods_json column from oauth_clients."""
    op.drop_column("oauth_clients", "allowed_auth_methods_json")
