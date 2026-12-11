"""Add persistent engagement for official feed cards.

Revision ID: canonical_government_feed_engagement_017
Revises: canonical_oauth_identities_016
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_government_feed_engagement_017"
down_revision = "canonical_oauth_identities_016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "government_feed_reactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("reaction", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "event_id", "reaction", name="uq_government_feed_reaction"),
        sa.CheckConstraint("reaction IN ('like','disagree')", name="ck_government_feed_reaction_value"),
    )
    op.create_index("ix_government_feed_reactions_user_id", "government_feed_reactions", ["user_id"])
    op.create_index("ix_government_feed_reactions_event_id", "government_feed_reactions", ["event_id"])
    op.create_table(
        "government_feed_bookmarks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "event_id", name="uq_government_feed_bookmark"),
    )
    op.create_index("ix_government_feed_bookmarks_user_id", "government_feed_bookmarks", ["user_id"])
    op.create_index("ix_government_feed_bookmarks_event_id", "government_feed_bookmarks", ["event_id"])
    op.create_table(
        "government_feed_comments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("event_id", sa.String(100), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 10000", name="ck_government_feed_comment_body_length"),
    )
    op.create_index("ix_government_feed_comments_event_id", "government_feed_comments", ["event_id"])
    op.create_index("ix_government_feed_comments_author_id", "government_feed_comments", ["author_id"])
    op.create_index("ix_government_feed_comments_created_at", "government_feed_comments", ["created_at"])


def downgrade() -> None:
    op.drop_table("government_feed_comments")
    op.drop_table("government_feed_bookmarks")
    op.drop_table("government_feed_reactions")
