"""Install the Agenda member-importance vote table on production.

The canonical Alembic graph is reserved for new databases. Existing Hetzner
databases are upgraded by the idempotent jobs run before the blue/green API
candidate starts, so this migration must remain safe to execute on every
deploy.
"""

from __future__ import annotations

from sqlalchemy import Column, DateTime, MetaData, String, Table, delete, inspect, select
from sqlalchemy.sql import func

from models.database import engine
from models.issue_models import AgendaImportanceVote


RESET_MARKER = "brand_new_agenda_counts_2026_12_13"


def _marker_table(connection) -> Table:
    metadata = MetaData()
    table = Table(
        "agenda_importance_migration_markers",
        metadata,
        Column("name", String(100), primary_key=True),
        Column("applied_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    )
    table.create(bind=connection, checkfirst=True)
    return table


def upgrade(connection) -> bool:
    """Create the schema and reset pre-launch votes exactly once."""
    table = AgendaImportanceVote.__table__
    table_created = table.name not in inspect(connection).get_table_names()
    table.create(bind=connection, checkfirst=True)

    markers = _marker_table(connection)
    reset_applied = connection.execute(
        select(markers.c.name).where(markers.c.name == RESET_MARKER)
    ).scalar_one_or_none()
    if reset_applied is None:
        connection.execute(delete(table))
        connection.execute(markers.insert().values(name=RESET_MARKER))

    return table_created


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Agenda importance vote schema ready (changed={changed})")


if __name__ == "__main__":
    main()

