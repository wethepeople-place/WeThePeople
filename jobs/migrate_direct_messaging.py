"""Idempotently install private direct-messaging tables in production."""

from __future__ import annotations

from sqlalchemy import inspect

from models.database import engine
from models.messaging_models import (
    DirectConversation,
    DirectMessage,
    DirectMessagePreference,
    DirectMessageReadState,
    DirectMessageReport,
)


TABLES = (
    DirectConversation.__table__,
    DirectMessage.__table__,
    DirectMessageReadState.__table__,
    DirectMessagePreference.__table__,
    DirectMessageReport.__table__,
)


def upgrade(connection) -> list[str]:
    """Create any missing messaging tables and return their names."""

    existing = set(inspect(connection).get_table_names())
    if "users" not in existing:
        raise RuntimeError("users table is missing; refusing to install messaging tables")

    created: list[str] = []
    for table in TABLES:
        if table.name in existing:
            continue
        table.create(bind=connection, checkfirst=True)
        created.append(table.name)
        existing.add(table.name)
    return created


def main() -> None:
    with engine.begin() as connection:
        created = upgrade(connection)
    print(f"Direct messaging schema ready (created={created})")


if __name__ == "__main__":
    main()
