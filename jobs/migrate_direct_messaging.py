"""Idempotently install and upgrade private direct-messaging tables."""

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


def _upgrade_sqlite_preference_policy(connection) -> bool:
    """Rebuild the SQLite preference table when it lacks ``everyone``.

    SQLite cannot alter a CHECK constraint in place. The production deploy
    therefore performs a transactional table rebuild while preserving every
    member's current preference and timestamp.
    """

    if connection.dialect.name != "sqlite":
        return False
    checks = inspect(connection).get_check_constraints("direct_message_preferences")
    if any("everyone" in str(check.get("sqltext") or "").lower() for check in checks):
        return False

    legacy_table = "direct_message_preferences_policy_legacy"
    connection.exec_driver_sql(f'DROP TABLE IF EXISTS "{legacy_table}"')
    connection.exec_driver_sql(
        f'ALTER TABLE "direct_message_preferences" RENAME TO "{legacy_table}"'
    )
    DirectMessagePreference.__table__.create(bind=connection, checkfirst=False)
    connection.exec_driver_sql(
        "INSERT INTO direct_message_preferences (user_id, policy, updated_at) "
        f'SELECT user_id, policy, updated_at FROM "{legacy_table}"'
    )
    connection.exec_driver_sql(f'DROP TABLE "{legacy_table}"')
    return True


def upgrade(connection) -> list[str]:
    """Create missing messaging tables and apply safe in-place upgrades."""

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

    if "direct_message_preferences" in existing:
        _upgrade_sqlite_preference_policy(connection)
    return created


def main() -> None:
    with engine.begin() as connection:
        created = upgrade(connection)
    print(f"Direct messaging schema ready (created={created})")


if __name__ == "__main__":
    main()

