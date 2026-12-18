"""Add reviewer audit fields to community agenda proposals.

Revision ID: canonical_agenda_reviews_033
Revises: canonical_creator_video_agendas_032
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_agenda_reviews_033"
down_revision = "canonical_creator_video_agendas_032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("agenda_proposals") as batch_op:
        batch_op.add_column(sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.create_foreign_key(
            "fk_agenda_proposals_reviewed_by_user_id_users",
            "users",
            ["reviewed_by_user_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index(
            "ix_agenda_proposals_reviewed_by_user_id",
            ["reviewed_by_user_id"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("agenda_proposals") as batch_op:
        batch_op.drop_index("ix_agenda_proposals_reviewed_by_user_id")
        batch_op.drop_constraint(
            "fk_agenda_proposals_reviewed_by_user_id_users",
            type_="foreignkey",
        )
        batch_op.drop_column("reviewed_at")
        batch_op.drop_column("reviewed_by_user_id")
