"""Add user-submitted community agenda proposals.

Revision ID: canonical_agenda_proposals_011
Revises: canonical_community_agenda_010
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_agenda_proposals_011"
down_revision = "canonical_community_agenda_010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agenda_proposals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("author_id", sa.Integer(), nullable=False),
        sa.Column("source_post_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("summary", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="proposed", nullable=False),
        sa.Column("support_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("approved_issue_slug", sa.String(length=100), nullable=True),
        sa.Column("duplicate_of_id", sa.Integer(), nullable=True),
        sa.Column("review_note", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint(
            "status IN ('proposed','approved','merged','rejected')",
            name="ck_agenda_proposal_status",
        ),
        sa.ForeignKeyConstraint(["author_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_post_id"], ["discussion_posts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_issue_slug"], ["issues.slug"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["duplicate_of_id"], ["agenda_proposals.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("slug", name="uq_agenda_proposal_slug"),
        sa.UniqueConstraint("source_post_id", name="uq_agenda_proposal_source_post"),
    )
    op.create_index("ix_agenda_proposals_slug", "agenda_proposals", ["slug"])
    op.create_index("ix_agenda_proposals_author_id", "agenda_proposals", ["author_id"])
    op.create_index("ix_agenda_proposals_source_post_id", "agenda_proposals", ["source_post_id"])
    op.create_index("ix_agenda_proposals_status", "agenda_proposals", ["status"])
    op.create_index("ix_agenda_proposals_approved_issue_slug", "agenda_proposals", ["approved_issue_slug"])

    op.create_table(
        "agenda_proposal_supports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("proposal_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["proposal_id"], ["agenda_proposals.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("proposal_id", "user_id", name="uq_agenda_proposal_support"),
    )
    op.create_index("ix_agenda_proposal_supports_proposal_id", "agenda_proposal_supports", ["proposal_id"])
    op.create_index("ix_agenda_proposal_supports_user_id", "agenda_proposal_supports", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_agenda_proposal_supports_user_id", table_name="agenda_proposal_supports")
    op.drop_index("ix_agenda_proposal_supports_proposal_id", table_name="agenda_proposal_supports")
    op.drop_table("agenda_proposal_supports")
    op.drop_index("ix_agenda_proposals_approved_issue_slug", table_name="agenda_proposals")
    op.drop_index("ix_agenda_proposals_status", table_name="agenda_proposals")
    op.drop_index("ix_agenda_proposals_source_post_id", table_name="agenda_proposals")
    op.drop_index("ix_agenda_proposals_author_id", table_name="agenda_proposals")
    op.drop_index("ix_agenda_proposals_slug", table_name="agenda_proposals")
    op.drop_table("agenda_proposals")
