"""Add the durable system-event ledger.

Revision ID: canonical_system_events_018
Revises: canonical_government_feed_engagement_017
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_system_events_018"
down_revision = "canonical_government_feed_engagement_017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_key", sa.String(100), nullable=False),
        sa.Column("event_type", sa.String(80), nullable=False),
        sa.Column("source_type", sa.String(80), nullable=False),
        sa.Column("source_record_id", sa.String(120), nullable=False),
        sa.Column("source_label", sa.String(160), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("publish_state", sa.String(20), server_default="published", nullable=False),
        sa.Column("suppression_reason", sa.String(255), nullable=True),
        sa.Column("backfill_status", sa.String(20), server_default="live", nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("payload_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("importance", sa.Integer(), server_default="0", nullable=False),
        sa.Column("issue_slug", sa.String(100), nullable=True),
        sa.Column("bill_id", sa.String(100), nullable=True),
        sa.Column("person_id", sa.String(100), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("event_key", name="uq_system_event_key"),
        sa.CheckConstraint(
            "publish_state IN ('pending','published','suppressed')",
            name="ck_system_event_publish_state",
        ),
        sa.CheckConstraint(
            "backfill_status IN ('live','backfilled','pending','failed')",
            name="ck_system_event_backfill_status",
        ),
    )
    for column in (
        "event_key", "event_type", "source_type", "source_record_id",
        "publish_state", "backfill_status", "importance", "issue_slug",
        "bill_id", "person_id", "occurred_at", "published_at", "last_seen_at",
    ):
        op.create_index(f"ix_system_events_{column}", "system_events", [column])
    op.create_index(
        "ix_system_events_public_feed",
        "system_events",
        ["publish_state", "event_type", "occurred_at"],
    )
    op.create_index(
        "ix_system_events_source_identity",
        "system_events",
        ["source_type", "source_record_id"],
    )


def downgrade() -> None:
    op.drop_table("system_events")
