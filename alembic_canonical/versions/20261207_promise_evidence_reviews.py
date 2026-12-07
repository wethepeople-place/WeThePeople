"""Add the promise evidence discovery and editorial-review queue.

Revision ID: canonical_promise_evidence_012
Revises: canonical_agenda_proposals_011
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_promise_evidence_012"
down_revision = "canonical_agenda_proposals_011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "promise_evidence_reviews",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("promise_id", sa.Integer(), nullable=False),
        sa.Column("person_id", sa.String(length=100), nullable=False),
        sa.Column("evidence_type", sa.String(length=10), nullable=False),
        sa.Column("evidence_key", sa.String(length=200), nullable=False),
        sa.Column("bill_id", sa.String(length=100), nullable=True),
        sa.Column("vote_id", sa.Integer(), nullable=True),
        sa.Column("review_status", sa.String(length=20), server_default="pending", nullable=False),
        sa.Column("disposition", sa.String(length=20), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("discovery_score", sa.Float(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("reviewer", sa.String(length=200), nullable=True),
        sa.Column("source_revision", sa.String(length=100), nullable=True),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=True),
        sa.CheckConstraint("evidence_type IN ('bill','vote')", name="ck_promise_evidence_type"),
        sa.CheckConstraint("review_status IN ('pending','approved','rejected')", name="ck_promise_evidence_status"),
        sa.CheckConstraint(
            "disposition IS NULL OR disposition IN ('supports','contradicts','related')",
            name="ck_promise_evidence_disposition",
        ),
        sa.ForeignKeyConstraint(["promise_id"], ["promises.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("promise_id", "evidence_key", name="uq_promise_evidence_review"),
    )
    for column in ("promise_id", "person_id", "evidence_type", "bill_id", "vote_id", "review_status", "disposition"):
        op.create_index(f"ix_promise_evidence_reviews_{column}", "promise_evidence_reviews", [column])


def downgrade() -> None:
    for column in ("disposition", "review_status", "vote_id", "bill_id", "evidence_type", "person_id", "promise_id"):
        op.drop_index(f"ix_promise_evidence_reviews_{column}", table_name="promise_evidence_reviews")
    op.drop_table("promise_evidence_reviews")
