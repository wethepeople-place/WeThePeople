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
    with op.batch_alter_table("discussion_images") as batch:
        batch.alter_column("post_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("reply_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_discussion_images_reply_id",
            "discussion_replies",
            ["reply_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_index("ix_discussion_images_reply_id", ["reply_id"])
        batch.create_unique_constraint("uq_discussion_image_reply", ["reply_id"])
        batch.create_check_constraint(
            "ck_discussion_image_one_owner",
            "(CASE WHEN post_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN reply_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
        )


def downgrade() -> None:
    op.execute("DELETE FROM discussion_images WHERE reply_id IS NOT NULL")
    with op.batch_alter_table("discussion_images") as batch:
        batch.drop_constraint("ck_discussion_image_one_owner", type_="check")
        batch.drop_constraint("uq_discussion_image_reply", type_="unique")
        batch.drop_index("ix_discussion_images_reply_id")
        batch.drop_constraint("fk_discussion_images_reply_id", type_="foreignkey")
        batch.drop_column("reply_id")
        batch.alter_column("post_id", existing_type=sa.Integer(), nullable=False)

