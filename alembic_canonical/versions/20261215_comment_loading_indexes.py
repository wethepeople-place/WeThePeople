"""Add composite indexes for fast comment thread reads.

Revision ID: canonical_comment_loading_indexes_030
Revises: canonical_user_feed_preferences_029
"""

from alembic import op


revision = "canonical_comment_loading_indexes_030"
down_revision = "canonical_user_feed_preferences_029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_discussion_replies_post_status_created",
        "discussion_replies",
        ["post_id", "moderation_status", "created_at"],
    )
    op.create_index(
        "ix_discussion_reactions_target_reaction",
        "discussion_reactions",
        ["target_type", "target_id", "reaction"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_discussion_reactions_target_reaction",
        table_name="discussion_reactions",
    )
    op.drop_index(
        "ix_discussion_replies_post_status_created",
        table_name="discussion_replies",
    )
