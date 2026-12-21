"""Persist optimized community-video poster images.

Revision ID: canonical_video_poster_cache_034
Revises: canonical_agenda_reviews_033
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_video_poster_cache_034"
down_revision = "canonical_agenda_reviews_033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("discussion_video_links") as batch_op:
        batch_op.add_column(sa.Column("poster_data", sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column("poster_content_type", sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column("poster_cached_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("discussion_video_links") as batch_op:
        batch_op.drop_column("poster_cached_at")
        batch_op.drop_column("poster_content_type")
        batch_op.drop_column("poster_data")
