"""Add saved state and reactions for every comment surface.

Revision ID: canonical_comment_actions_028
Revises: canonical_act_petitions_027
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_comment_actions_028"
down_revision = "canonical_act_petitions_027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discussion_reply_bookmarks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reply_id", sa.Integer(), sa.ForeignKey("discussion_replies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "reply_id", name="uq_discussion_reply_bookmark"),
    )
    op.create_index("ix_discussion_reply_bookmarks_user_id", "discussion_reply_bookmarks", ["user_id"])
    op.create_index("ix_discussion_reply_bookmarks_reply_id", "discussion_reply_bookmarks", ["reply_id"])

    op.create_table(
        "government_feed_comment_reactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("comment_id", sa.Integer(), sa.ForeignKey("government_feed_comments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reaction", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("reaction IN ('like','disagree')", name="ck_government_feed_comment_reaction_value"),
        sa.UniqueConstraint("user_id", "comment_id", "reaction", name="uq_government_feed_comment_reaction"),
    )
    op.create_index("ix_government_feed_comment_reactions_user_id", "government_feed_comment_reactions", ["user_id"])
    op.create_index("ix_government_feed_comment_reactions_comment_id", "government_feed_comment_reactions", ["comment_id"])

    op.create_table(
        "government_feed_comment_bookmarks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("comment_id", sa.Integer(), sa.ForeignKey("government_feed_comments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "comment_id", name="uq_government_feed_comment_bookmark"),
    )
    op.create_index("ix_government_feed_comment_bookmarks_user_id", "government_feed_comment_bookmarks", ["user_id"])
    op.create_index("ix_government_feed_comment_bookmarks_comment_id", "government_feed_comment_bookmarks", ["comment_id"])


def downgrade() -> None:
    op.drop_index("ix_government_feed_comment_bookmarks_comment_id", table_name="government_feed_comment_bookmarks")
    op.drop_index("ix_government_feed_comment_bookmarks_user_id", table_name="government_feed_comment_bookmarks")
    op.drop_table("government_feed_comment_bookmarks")
    op.drop_index("ix_government_feed_comment_reactions_comment_id", table_name="government_feed_comment_reactions")
    op.drop_index("ix_government_feed_comment_reactions_user_id", table_name="government_feed_comment_reactions")
    op.drop_table("government_feed_comment_reactions")
    op.drop_index("ix_discussion_reply_bookmarks_reply_id", table_name="discussion_reply_bookmarks")
    op.drop_index("ix_discussion_reply_bookmarks_user_id", table_name="discussion_reply_bookmarks")
    op.drop_table("discussion_reply_bookmarks")

