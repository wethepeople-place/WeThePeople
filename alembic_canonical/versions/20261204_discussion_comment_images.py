"""Allow sanitized images on discussion comments.

Revision ID: canonical_comment_images_007
Revises: canonical_external_preds_006
Create Date: 2026-12-04
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_comment_images_007"
down_revision = "canonical_external_preds_006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("discussion_images", "post_id", existing_type=sa.Integer(), nullable=True)
    op.add_column("discussion_images", sa.Column("reply_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_discussion_images_reply_id",
        "discussion_images",
        "discussion_replies",
        ["reply_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_discussion_images_reply_id", "discussion_images", ["reply_id"])
    op.create_unique_constraint("uq_discussion_image_reply", "discussion_images", ["reply_id"])
    op.create_check_constraint(
        "ck_discussion_image_one_owner",
        "discussion_images",
        "(CASE WHEN post_id IS NOT NULL THEN 1 ELSE 0 END) + "
        "(CASE WHEN reply_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
    )


def downgrade() -> None:
    op.execute("DELETE FROM discussion_images WHERE reply_id IS NOT NULL")
    op.drop_constraint("ck_discussion_image_one_owner", "discussion_images", type_="check")
    op.drop_constraint("uq_discussion_image_reply", "discussion_images", type_="unique")
    op.drop_index("ix_discussion_images_reply_id", table_name="discussion_images")
    op.drop_constraint("fk_discussion_images_reply_id", "discussion_images", type_="foreignkey")
    op.drop_column("discussion_images", "reply_id")
    op.alter_column("discussion_images", "post_id", existing_type=sa.Integer(), nullable=False)

