"""Add daily Civic Guide agenda freshness snapshots.

Revision ID: canonical_agenda_guide_012
Revises: canonical_agenda_proposals_011
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_agenda_guide_012"
down_revision = "canonical_agenda_proposals_011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "agenda_guide_snapshots",
        sa.Column(
            "issue_slug",
            sa.String(length=100),
            sa.ForeignKey("issues.slug", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("snapshot_json", sa.Text(), server_default="{}", nullable=False),
        sa.Column("bill_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("evidence_series_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("video_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("latest_bill_action_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "refreshed_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_agenda_guide_snapshots_refreshed_at",
        "agenda_guide_snapshots",
        ["refreshed_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_agenda_guide_snapshots_refreshed_at",
        table_name="agenda_guide_snapshots",
    )
    op.drop_table("agenda_guide_snapshots")
