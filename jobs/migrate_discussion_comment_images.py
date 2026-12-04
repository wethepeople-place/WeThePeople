"""Idempotently add reply-owned images to an existing production database."""

from __future__ import annotations

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from models.database import engine


def upgrade(connection: sa.Connection) -> bool:
    inspector = sa.inspect(connection)
    if "discussion_images" not in inspector.get_table_names():
        raise RuntimeError("discussion_images table is missing")

    columns = {column["name"]: column for column in inspector.get_columns("discussion_images")}
    if "reply_id" in columns:
        if not columns["post_id"]["nullable"]:
            raise RuntimeError("discussion_images is partially migrated: post_id is still required")
        return False

    context = MigrationContext.configure(connection)
    operations = Operations(context)
    options = {"recreate": "always"} if connection.dialect.name == "sqlite" else {}
    with operations.batch_alter_table("discussion_images", **options) as batch:
        batch.alter_column("post_id", existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column("reply_id", sa.Integer(), nullable=True))
        batch.create_foreign_key(
            "fk_discussion_images_reply_id",
            "discussion_replies",
            ["reply_id"],
            ["id"],
            ondelete="CASCADE",
        )
        batch.create_index("ix_discussion_images_reply_id", ["reply_id"])
        batch.create_unique_constraint("uq_discussion_image_reply", ["reply_id"])
        batch.create_check_constraint(
            "ck_discussion_image_one_owner",
            "(CASE WHEN post_id IS NOT NULL THEN 1 ELSE 0 END) + "
            "(CASE WHEN reply_id IS NOT NULL THEN 1 ELSE 0 END) = 1",
        )
    return True


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print("discussion_images migration applied" if changed else "discussion_images migration already applied")


if __name__ == "__main__":
    main()

