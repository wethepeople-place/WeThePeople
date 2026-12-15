"""Add persistent per-user main-feed preferences.

Revision ID: canonical_user_feed_preferences_029
Revises: canonical_comment_actions_028
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_user_feed_preferences_029"
down_revision = "canonical_comment_actions_028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_feed_preferences",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("hidden_types_json", sa.Text(), server_default="[]", nullable=False),
        sa.Column("community_scope", sa.String(length=20), server_default="everyone", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "community_scope IN ('everyone','following')",
            name="ck_user_feed_preference_community_scope",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("user_feed_preferences")

