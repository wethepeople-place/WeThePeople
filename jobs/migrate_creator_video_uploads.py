"""Install and upgrade creator-video upload storage in production.

Production uses idempotent migration jobs during the blue/green deploy.  Keep
this migration separate from feature activation: the discussion API joins this
table while serializing every community post, even when creator uploads are
disabled.
"""

from __future__ import annotations

from sqlalchemy import inspect

# Register every foreign-key target before creating the creator table.
from models import auth_models as _auth_models  # noqa: F401
from models import issue_models as _issue_models  # noqa: F401
from models import social_models as _social_models  # noqa: F401
from models.creator_video_models import CreatorVideoUpload
from models.database import engine


ADDED_COLUMNS = (
    ("ingest_method", "VARCHAR(20) DEFAULT 'direct_upload' NOT NULL"),
    ("source_host", "VARCHAR(253)"),
    ("source_url_hash", "VARCHAR(64)"),
    ("proposed_agenda_title", "VARCHAR(160)"),
    ("proposed_agenda_summary", "VARCHAR(1000)"),
)


def upgrade(connection) -> list[str]:
    """Create the table or add the remote-import columns idempotently."""

    existing_tables = set(inspect(connection).get_table_names())
    required_tables = {"users", "issues", "discussion_posts"}
    missing_dependencies = sorted(required_tables - existing_tables)
    if missing_dependencies:
        raise RuntimeError(
            "Creator video dependencies are missing: " + ", ".join(missing_dependencies)
        )

    if CreatorVideoUpload.__tablename__ not in existing_tables:
        CreatorVideoUpload.__table__.create(bind=connection, checkfirst=True)
        return [CreatorVideoUpload.__tablename__]

    existing_columns = {
        column["name"]
        for column in inspect(connection).get_columns(CreatorVideoUpload.__tablename__)
    }
    added: list[str] = []
    for column_name, definition in ADDED_COLUMNS:
        if column_name in existing_columns:
            continue
        connection.exec_driver_sql(
            f'ALTER TABLE "{CreatorVideoUpload.__tablename__}" '
            f'ADD COLUMN "{column_name}" {definition}'
        )
        added.append(column_name)
    return added


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Creator video schema ready (changed={changed})")


if __name__ == "__main__":
    main()



