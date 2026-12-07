"""Add advisory community judgments for pending promise evidence.

Revision ID: canonical_promise_community_014
Revises: canonical_promise_evidence_013
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_promise_community_014"
down_revision = "canonical_promise_evidence_013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "promise_evidence_community_votes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("review_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("choice", sa.String(length=20), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "choice IN ('supports','contradicts','related','irrelevant')",
            name="ck_promise_evidence_community_choice",
        ),
        sa.ForeignKeyConstraint(
            ["review_id"],
            ["promise_evidence_reviews.id"],
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "review_id",
            "user_id",
            name="uq_promise_evidence_community_voter",
        ),
    )
    for column in ("review_id", "user_id", "choice"):
        op.create_index(
            f"ix_promise_evidence_community_votes_{column}",
            "promise_evidence_community_votes",
            [column],
        )


def downgrade() -> None:
    for column in ("choice", "user_id", "review_id"):
        op.drop_index(
            f"ix_promise_evidence_community_votes_{column}",
            table_name="promise_evidence_community_votes",
        )
    op.drop_table("promise_evidence_community_votes")
