"""Store AI-produced bullet summaries for community videos.

Revision ID: canonical_video_summaries_008
Revises: canonical_comment_images_007
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_video_summaries_008"
down_revision = "canonical_comment_images_007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discussion_video_summaries",
        sa.Column("post_id", sa.Integer(), nullable=False),
        sa.Column("points", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "status IN ('pending','processing','ready','unavailable')",
            name="ck_discussion_video_summary_status",
        ),
        sa.ForeignKeyConstraint(["post_id"], ["discussion_posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("post_id"),
    )
    op.create_index(
        "ix_discussion_video_summaries_status",
        "discussion_video_summaries",
        ["status"],
    )


def downgrade() -> None:
    op.drop_index("ix_discussion_video_summaries_status", table_name="discussion_video_summaries")
    op.drop_table("discussion_video_summaries")
