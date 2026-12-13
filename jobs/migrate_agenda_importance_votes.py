"""Install the Agenda member-importance vote table on production.

The canonical Alembic graph is reserved for new databases. Existing Hetzner
databases are upgraded by the idempotent jobs run before the blue/green API
candidate starts, so this migration must remain safe to execute on every
deploy.
"""

from __future__ import annotations

from sqlalchemy import inspect

from models.database import engine
from models.issue_models import AgendaImportanceVote


def upgrade(connection) -> bool:
    """Create the vote table and its index before the new API is activated."""
    table = AgendaImportanceVote.__table__
    if table.name in inspect(connection).get_table_names():
        return False
    table.create(bind=connection, checkfirst=True)
    return True


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Agenda importance vote schema ready (changed={changed})")


if __name__ == "__main__":
    main()
