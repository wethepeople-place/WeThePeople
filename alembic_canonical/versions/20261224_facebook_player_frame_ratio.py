"""Persist Facebook player dimensions as a width-to-height ratio."""

from alembic import op
import sqlalchemy as sa

revision = "canonical_fb_frame_ratio_037"
down_revision = "canonical_video_frame_aspect_036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("discussion_video_links", sa.Column("frame_ratio", sa.Float(), nullable=True))
    # Facebook's public player confirmed 1280x720 for the reported Reel.
    op.execute(sa.text(
        "UPDATE discussion_video_links SET frame_ratio = 1280.0 / 720.0 "
        "WHERE provider = 'facebook' AND provider_video_id = '1114315878292327' AND frame_ratio IS NULL"
    ))


def downgrade() -> None:
    op.drop_column("discussion_video_links", "frame_ratio")
