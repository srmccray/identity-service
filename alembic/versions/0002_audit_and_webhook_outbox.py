"""Add audit_events, webhook_endpoints, and webhook_outbox tables.

Revision ID: 0002_audit_and_webhook_outbox
Revises: 0001_baseline
Create Date: 2026-12-18 00:05:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002_audit_and_webhook_outbox"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create hash-chained audit event and transactional webhook outbox tables."""
    op.create_table(
        "audit_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("prev_hash", sa.String(length=64), nullable=False),
        sa.Column("event_hash", sa.String(length=64), nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=True),
        sa.Column("subject_id", sa.String(length=64), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_events_seq", "audit_events", ["seq"], unique=True)
    op.create_index("ix_audit_events_event_type", "audit_events", ["event_type"], unique=False)
    op.create_index("ix_audit_events_actor_id", "audit_events", ["actor_id"], unique=False)
    op.create_index("ix_audit_events_subject_id", "audit_events", ["subject_id"], unique=False)

    op.create_table(
        "webhook_endpoints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("url", sa.String(length=512), nullable=False),
        sa.Column("signing_secret", sa.String(length=255), nullable=False),
        sa.Column("event_types_json", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "webhook_outbox",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("endpoint_id", sa.String(length=36), nullable=False),
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=128), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["endpoint_id"],
            ["webhook_endpoints.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_webhook_outbox_endpoint_id",
        "webhook_outbox",
        ["endpoint_id"],
        unique=False,
    )
    op.create_index("ix_webhook_outbox_event_id", "webhook_outbox", ["event_id"], unique=False)
    op.create_index(
        "ix_webhook_outbox_event_type",
        "webhook_outbox",
        ["event_type"],
        unique=False,
    )
    op.create_index("ix_webhook_outbox_status", "webhook_outbox", ["status"], unique=False)


def downgrade() -> None:
    """Drop webhook outbox, webhook endpoints, and audit events tables."""
    op.drop_index("ix_webhook_outbox_status", table_name="webhook_outbox")
    op.drop_index("ix_webhook_outbox_event_type", table_name="webhook_outbox")
    op.drop_index("ix_webhook_outbox_event_id", table_name="webhook_outbox")
    op.drop_index("ix_webhook_outbox_endpoint_id", table_name="webhook_outbox")
    op.drop_table("webhook_outbox")

    op.drop_table("webhook_endpoints")

    op.drop_index("ix_audit_events_subject_id", table_name="audit_events")
    op.drop_index("ix_audit_events_actor_id", table_name="audit_events")
    op.drop_index("ix_audit_events_event_type", table_name="audit_events")
    op.drop_index("ix_audit_events_seq", table_name="audit_events")
    op.drop_table("audit_events")
