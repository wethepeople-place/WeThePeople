"""Add sanitized images attached to community feed posts.

Revision ID: canonical_discussion_images_004
Revises: canonical_external_forecasts_003
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_discussion_images_004"
down_revision = "canonical_external_forecasts_003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discussion_images",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(length=36), nullable=False),
        sa.Column("post_id", sa.Integer(), nullable=False),
        sa.Column("content_type", sa.String(length=50), nullable=False, server_default="image/webp"),
        sa.Column("image_data", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("alt_text", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("content_type = 'image/webp'", name="ck_discussion_image_content_type"),
        sa.CheckConstraint("size_bytes BETWEEN 1 AND 5242880", name="ck_discussion_image_size"),
        sa.CheckConstraint("width BETWEEN 1 AND 4096", name="ck_discussion_image_width"),
        sa.CheckConstraint("height BETWEEN 1 AND 4096", name="ck_discussion_image_height"),
        sa.ForeignKeyConstraint(["post_id"], ["discussion_posts.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("post_id", name="uq_discussion_image_post"),
        sa.UniqueConstraint("public_id", name="uq_discussion_image_public_id"),
    )
    op.create_index("ix_discussion_images_public_id", "discussion_images", ["public_id"], unique=False)
    op.create_index("ix_discussion_images_post_id", "discussion_images", ["post_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_discussion_images_post_id", table_name="discussion_images")
    op.drop_index("ix_discussion_images_public_id", table_name="discussion_images")
    op.drop_table("discussion_images")

