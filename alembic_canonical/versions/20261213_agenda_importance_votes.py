"""Track member Yes/No importance responses on Agenda topics.

Revision ID: canonical_agenda_importance_022
Revises: canonical_government_directory_021
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_agenda_importance_022"
down_revision = "canonical_government_directory_021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agenda_importance_votes",
        sa.Column(
            "issue_slug",
            sa.String(length=100),
            sa.ForeignKey("issues.slug", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("choice", sa.String(length=3), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("choice IN ('yes','no')", name="ck_agenda_importance_vote_choice"),
    )
    op.create_index(
        "ix_agenda_importance_votes_issue_choice",
        "agenda_importance_votes",
        ["issue_slug", "choice"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agenda_importance_votes_issue_choice",
        table_name="agenda_importance_votes",
    )
    op.drop_table("agenda_importance_votes")
