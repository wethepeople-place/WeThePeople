"""Add durable per-user feed impressions.

Revision ID: canonical_feed_impressions_031
Revises: canonical_comment_loading_indexes_030
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_feed_impressions_031"
down_revision = "canonical_comment_loading_indexes_030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feed_impressions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("item_key", sa.String(length=200), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("view_count", sa.Integer(), server_default="1", nullable=False),
        sa.Column("visible_ms", sa.Integer(), server_default="0", nullable=False),
        sa.UniqueConstraint("user_id", "item_key", name="uq_feed_impression_user_item"),
    )
    op.create_index("ix_feed_impressions_user_id", "feed_impressions", ["user_id"])
    op.create_index("ix_feed_impressions_user_last_seen", "feed_impressions", ["user_id", "last_seen_at"])


def downgrade() -> None:
    op.drop_index("ix_feed_impressions_user_last_seen", table_name="feed_impressions")
    op.drop_index("ix_feed_impressions_user_id", table_name="feed_impressions")
    op.drop_table("feed_impressions")


