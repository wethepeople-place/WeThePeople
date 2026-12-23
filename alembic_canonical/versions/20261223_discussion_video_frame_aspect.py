"""Preserve responsive frame aspect for resolved social-video links.

Revision ID: canonical_video_frame_aspect_036
Revises: canonical_source_heartbeat_035
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_video_frame_aspect_036"
down_revision = "canonical_source_heartbeat_035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("discussion_video_links") as batch_op:
        batch_op.add_column(
            sa.Column("frame_aspect", sa.String(length=10), nullable=False, server_default="landscape")
        )

    # These three production rows were submitted as /share/v/ links before
    # layout metadata was persisted. Resolution converted them to /watch URLs,
    # so their original portrait hint cannot be reconstructed from the row.
    op.execute(
        sa.text(
            "UPDATE discussion_video_links SET frame_aspect = 'portrait' "
            "WHERE provider = 'facebook' AND provider_video_id IN "
            "('1197674469801264', '1829019772558547', '941678788305608')"
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("discussion_video_links") as batch_op:
        batch_op.drop_column("frame_aspect")
