"""Add persistent dislikes for reviewed videos.

Revision ID: canonical_video_dislikes_009
Revises: canonical_video_summaries_008
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_video_dislikes_009"
down_revision = "canonical_video_summaries_008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "video_dislikes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("video_id", sa.String(length=100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_id"], ["videos.video_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "video_id", name="uq_video_dislike_user_video"),
    )
    op.create_index("ix_video_dislikes_user_id", "video_dislikes", ["user_id"])
    op.create_index("ix_video_dislikes_video_id", "video_dislikes", ["video_id"])


def downgrade() -> None:
    op.drop_index("ix_video_dislikes_video_id", table_name="video_dislikes")
    op.drop_index("ix_video_dislikes_user_id", table_name="video_dislikes")
    op.drop_table("video_dislikes")
