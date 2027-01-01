"""Reserve existing community links without deleting historical duplicates."""
from alembic import context, op
import sqlalchemy as sa

from jobs.migrate_discussion_links import backfill

revision = "canonical_link_dedupe_038"
down_revision = "canonical_fb_frame_ratio_037"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("discussion_posts", sa.Column("link_key", sa.String(128)))
    if context.is_offline_mode():
        # Offline PostgreSQL scripts cannot run the Python URL parser. Cover
        # structured media and the canonical X URL appended by the composer.
        op.execute(r"""
            WITH links AS (
                SELECT p.id, p.moderation_status, COALESCE(
                    v.provider || ':' || v.provider_video_id,
                    'x:' || substring(p.body from 'https://x[.]com/[^/[:space:]]+/status/([0-9]{5,30})$')
                ) AS identity_key
                FROM discussion_posts p LEFT JOIN discussion_video_links v ON v.post_id = p.id
                WHERE p.moderation_status <> 'removed'
            ), ranked AS (
                SELECT id, identity_key, row_number() OVER (
                    PARTITION BY identity_key ORDER BY (moderation_status = 'published') DESC, id
                ) AS position FROM links WHERE identity_key IS NOT NULL
            )
            UPDATE discussion_posts SET link_key = ranked.identity_key
            FROM ranked WHERE ranked.id = discussion_posts.id AND ranked.position = 1
        """)
    else:
        backfill(op.get_bind())
    active = sa.text("moderation_status <> 'removed' AND link_key IS NOT NULL")
    op.create_index("uq_discussion_active_link", "discussion_posts", ["link_key"], unique=True,
                    sqlite_where=active, postgresql_where=active)


def downgrade():
    op.drop_index("uq_discussion_active_link", table_name="discussion_posts")
    op.drop_column("discussion_posts", "link_key")
