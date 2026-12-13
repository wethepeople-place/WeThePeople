"""Add administrator publishing controls for system-event sources.

Revision ID: canonical_system_source_controls_024
Revises: canonical_creator_video_uploads_023
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_system_source_controls_024"
down_revision = "canonical_creator_video_uploads_023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "system_event_source_controls",
        sa.Column("source_type", sa.String(length=80), primary_key=True),
        sa.Column("source_label", sa.String(length=160), nullable=False),
        sa.Column("is_paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("daily_publish_cap", sa.Integer(), nullable=True),
        sa.Column(
            "updated_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "daily_publish_cap IS NULL OR daily_publish_cap BETWEEN 1 AND 1000",
            name="ck_system_event_source_daily_cap",
        ),
    )
    op.create_index(
        "ix_system_event_source_controls_is_paused",
        "system_event_source_controls",
        ["is_paused"],
    )


def downgrade() -> None:
    op.drop_table("system_event_source_controls")
