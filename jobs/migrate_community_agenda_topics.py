"""Idempotently install supplemental community agenda topics in production."""

from __future__ import annotations

import sqlalchemy as sa

from models.database import engine
from services.community_agenda import POSTING_TOPICS


def upgrade(connection: sa.Connection) -> tuple[int, int]:
    inspector = sa.inspect(connection)
    if "issues" not in inspector.get_table_names():
        raise RuntimeError("issues table is missing")

    inserted = 0
    updated = 0
    for topic in POSTING_TOPICS:
        result = connection.execute(
            sa.text(
                """
                INSERT INTO issues (slug, title, summary)
                SELECT :slug, :title, :summary
                WHERE NOT EXISTS (
                    SELECT 1 FROM issues WHERE slug = :slug
                )
                """
            ),
            topic,
        )
        inserted += max(result.rowcount or 0, 0)

        result = connection.execute(
            sa.text(
                """
                UPDATE issues
                SET title = :title,
                    summary = COALESCE(summary, :summary),
                    updated_at = CURRENT_TIMESTAMP
                WHERE slug = :slug
                """
            ),
            topic,
        )
        updated += max(result.rowcount or 0, 0)

    return inserted, updated


def main() -> None:
    with engine.begin() as connection:
        inserted, updated = upgrade(connection)
    print(
        "Community agenda topics ready "
        f"(inserted={inserted}, updated={updated})"
    )


if __name__ == "__main__":
    main()
