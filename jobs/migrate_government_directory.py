"""Install the privacy-safe government-directory tables on production."""

from __future__ import annotations

from sqlalchemy import inspect

from models.database import engine
from models.government_directory import CivicAddressLookupCache, CivicProviderLookupAudit


TABLES = (
    CivicAddressLookupCache.__table__,
    CivicProviderLookupAudit.__table__,
)


def upgrade(connection) -> bool:
    """Create missing tables and indexes; remain safe to run on every deploy."""
    existing = set(inspect(connection).get_table_names())
    changed = False
    for table in TABLES:
        if table.name in existing:
            continue
        table.create(bind=connection, checkfirst=True)
        changed = True
    return changed


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Government directory schema ready (changed={changed})")


if __name__ == "__main__":
    main()
