"""Install link uniqueness and backfill older posts during rolling deployments."""
import sqlalchemy as sa


def _text_key(body):
    # Older X cards stored the canonical URL on the last line, after any commentary.
    from routers.discussions import _link_key

    last_line = body.rsplit("\n", 1)[-1]
    if last_line.startswith("https://x.com/") and "/status/" in last_line:
        body = last_line
    return _link_key(None, body, resolve_shares=False)


def backfill(db):
    """Claim the oldest public copy, preserving all pre-existing posts."""
    seen = set(db.execute(sa.text("""
        SELECT link_key FROM discussion_posts
        WHERE link_key IS NOT NULL AND moderation_status <> 'removed'
    """)).scalars())
    rows = db.execute(sa.text("""
        SELECT p.id, p.body, v.provider, v.provider_video_id
        FROM discussion_posts p LEFT JOIN discussion_video_links v ON v.post_id = p.id
        WHERE p.moderation_status <> 'removed' AND p.link_key IS NULL
          AND (v.post_id IS NOT NULL OR lower(p.body) LIKE '%http%')
        ORDER BY CASE WHEN p.moderation_status = 'published' THEN 0 ELSE 1 END, p.id
    """))
    for batch in rows.partitions(500):
        updates = []
        for post_id, body, provider, media_id in batch:
            key = f"{provider}:{media_id}" if provider else _text_key(body)
            if key and key not in seen:
                seen.add(key)
                updates.append({"key": key, "id": post_id})
        if updates:
            db.execute(sa.text("UPDATE discussion_posts SET link_key=:key WHERE id=:id"), updates)


def upgrade(db):
    inspector = sa.inspect(db)
    if "link_key" not in {c["name"] for c in inspector.get_columns("discussion_posts")}:
        db.execute(sa.text("ALTER TABLE discussion_posts ADD COLUMN link_key VARCHAR(128)"))
    backfill(db)
    db.execute(sa.text("""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_discussion_active_link
        ON discussion_posts (link_key)
        WHERE moderation_status <> 'removed' AND link_key IS NOT NULL
    """))


if __name__ == "__main__":
    from models.database import engine

    with engine.begin() as connection:
        upgrade(connection)
