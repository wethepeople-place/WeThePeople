"""Carry proposed agendas through moderated creator-video uploads.

Revision ID: canonical_creator_video_agendas_032
Revises: canonical_feed_impressions_031
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_creator_video_agendas_032"
down_revision = "canonical_feed_impressions_031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("creator_video_uploads") as batch_op:
        batch_op.add_column(sa.Column("proposed_agenda_title", sa.String(length=160), nullable=True))
        batch_op.add_column(sa.Column("proposed_agenda_summary", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("creator_video_uploads") as batch_op:
        batch_op.drop_column("proposed_agenda_summary")
        batch_op.drop_column("proposed_agenda_title")

