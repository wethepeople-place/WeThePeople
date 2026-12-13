"""Install Phase 8 system-event source controls on existing databases.

The canonical Alembic graph is reserved for new databases. Existing production
databases run these idempotent migration jobs before any backfill or API
candidate starts.
"""

from __future__ import annotations

from sqlalchemy import inspect

from models.database import engine
from models.social_models import SystemEventSourceControl


def upgrade(connection) -> bool:
    """Create the source-control table and index when they are absent."""

    table = SystemEventSourceControl.__table__
    table_created = table.name not in inspect(connection).get_table_names()
    table.create(bind=connection, checkfirst=True)
    return table_created


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"System-event source control schema ready (changed={changed})")


if __name__ == "__main__":
    main()
