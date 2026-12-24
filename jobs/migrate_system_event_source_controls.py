"""Install and seed system-event source controls on existing databases.

The canonical Alembic graph is reserved for new databases. Existing production
databases run these idempotent migration jobs before any backfill or API
candidate starts.
"""

from __future__ import annotations

from sqlalchemy import func, inspect, select

from models.database import engine
from models.social_models import SystemEvent, SystemEventSourceControl
from services.system_events import DEFAULT_SOURCE_DAILY_PUBLISH_CAP


def upgrade(connection) -> bool:
    """Create the source-control table or add reconciliation health columns."""

    table = SystemEventSourceControl.__table__
    table_created = table.name not in inspect(connection).get_table_names()
    table.create(bind=connection, checkfirst=True)
    if table_created:
        return True

    existing_columns = {
        column["name"]
        for column in inspect(connection).get_columns(table.name)
    }
    if "last_reconciled_at" in existing_columns:
        return False
    connection.exec_driver_sql(
        f'ALTER TABLE "{table.name}" '
        'ADD COLUMN "last_reconciled_at" TIMESTAMP'
    )
    return True


def seed_default_controls(connection) -> int:
    """Protect every existing source without overwriting administrator choices."""

    table_names = set(inspect(connection).get_table_names())
    if SystemEvent.__tablename__ not in table_names:
        return 0

    control_table = SystemEventSourceControl.__table__
    event_table = SystemEvent.__table__
    existing = set(connection.execute(select(control_table.c.source_type)).scalars())
    sources = connection.execute(
        select(
            event_table.c.source_type,
            func.max(event_table.c.source_label).label("source_label"),
        ).group_by(event_table.c.source_type)
    ).all()
    rows = [
        {
            "source_type": source_type,
            "source_label": source_label or source_type.replace("_", " ").title(),
            "is_paused": False,
            "daily_publish_cap": DEFAULT_SOURCE_DAILY_PUBLISH_CAP,
        }
        for source_type, source_label in sources
        if source_type not in existing
    ]
    if rows:
        connection.execute(control_table.insert(), rows)
    return len(rows)


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
        seeded = seed_default_controls(connection)
    print(
        "System-event source controls ready "
        f"(schema_changed={changed}, defaults_seeded={seeded}, "
        f"default_daily_cap={DEFAULT_SOURCE_DAILY_PUBLISH_CAP})"
    )


if __name__ == "__main__":
    main()
