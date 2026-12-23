"""Track successful system-source reconciliation checks.

Revision ID: canonical_source_heartbeat_035
Revises: canonical_video_poster_cache_034
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_source_heartbeat_035"
down_revision = "canonical_video_poster_cache_034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("system_event_source_controls") as batch_op:
        batch_op.add_column(
            sa.Column("last_reconciled_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("system_event_source_controls") as batch_op:
        batch_op.drop_column("last_reconciled_at")
