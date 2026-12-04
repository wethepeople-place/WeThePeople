
import sqlalchemy as sa

from jobs.migrate_discussion_comment_images import upgrade


def test_comment_image_migration_is_safe_and_idempotent():
    database = sa.create_engine("sqlite://")
    metadata = sa.MetaData()
    posts = sa.Table("discussion_posts", metadata, sa.Column("id", sa.Integer(), primary_key=True))
    replies = sa.Table(
        "discussion_replies",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=False),
    )
    images = sa.Table(
        "discussion_images",
        metadata,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_id", sa.String(36), nullable=False, unique=True),
        sa.Column("post_id", sa.Integer(), sa.ForeignKey("discussion_posts.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("content_type", sa.String(50), nullable=False),
        sa.Column("image_data", sa.LargeBinary(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("alt_text", sa.String(500)),
    )
    metadata.create_all(database)
    with database.begin() as connection:
        connection.execute(posts.insert().values(id=1))
        connection.execute(replies.insert().values(id=10, post_id=1))
        connection.execute(images.insert().values(
            id=1, public_id="post-image", post_id=1, content_type="image/webp",
            image_data=b"post", size_bytes=4, width=1, height=1,
        ))
        assert upgrade(connection) is True

    columns = {column["name"]: column for column in sa.inspect(database).get_columns("discussion_images")}
    assert columns["post_id"]["nullable"] is True
    assert columns["reply_id"]["nullable"] is True

    migrated = sa.Table("discussion_images", sa.MetaData(), autoload_with=database)
    with database.begin() as connection:
        connection.execute(migrated.insert().values(
            id=2, public_id="reply-image", reply_id=10, content_type="image/webp",
            image_data=b"reply", size_bytes=5, width=1, height=1,
        ))
        assert upgrade(connection) is False

