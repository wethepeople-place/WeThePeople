"""Add persistent poster-cache columns to legacy production databases."""

from sqlalchemy import inspect, text

from models.database import engine
from models.social_models import DiscussionVideoLink


def upgrade(connection) -> list[str]:
    columns = {
        str(column["name"])
        for column in inspect(connection).get_columns(DiscussionVideoLink.__tablename__)
    }
    changed: list[str] = []
    additions = (
        ("poster_data", "BLOB"),
        ("poster_content_type", "VARCHAR(50)"),
        ("poster_cached_at", "DATETIME"),
    )
    for name, column_type in additions:
        if name in columns:
            continue
        connection.execute(text(
            f"ALTER TABLE discussion_video_links ADD COLUMN {name} {column_type}"
        ))
        changed.append(name)
    return changed


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Community video poster cache ready (changed={changed})")


if __name__ == "__main__":
    main()
