"""Idempotently add and backfill unique public usernames."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy import inspect

from models.database import engine
from services.usernames import RESERVED_USERNAMES, username_base


def _unique_candidate(base: str, user_id: int, used: set[str]) -> str:
    candidate = base
    if candidate in used or candidate in RESERVED_USERNAMES:
        marker = f"_{user_id}"
        candidate = f"{base[: 30 - len(marker)].rstrip('_')}{marker}"
    suffix = 2
    while candidate in used or candidate in RESERVED_USERNAMES:
        marker = f"_{suffix}"
        candidate = f"{base[: 30 - len(marker)].rstrip('_')}{marker}"
        suffix += 1
    return candidate


def upgrade(connection: sa.Connection) -> tuple[bool, int]:
    inspector = inspect(connection)
    if "users" not in inspector.get_table_names():
        raise RuntimeError("users table is missing; refusing to install usernames")

    columns = {column["name"] for column in inspector.get_columns("users")}
    added_column = "username" not in columns
    if added_column:
        connection.execute(sa.text("ALTER TABLE users ADD COLUMN username VARCHAR(30)"))

    rows = connection.execute(
        sa.text("SELECT id, display_name, username FROM users ORDER BY id")
    ).mappings().all()
    used = {
        str(row["username"]).lower()
        for row in rows
        if row["username"] is not None and str(row["username"]).strip()
    }
    updated = 0
    for row in rows:
        if row["username"] is not None and str(row["username"]).strip():
            continue
        candidate = _unique_candidate(username_base(row["display_name"]), int(row["id"]), used)
        connection.execute(
            sa.text("UPDATE users SET username = :username WHERE id = :user_id"),
            {"username": candidate, "user_id": row["id"]},
        )
        used.add(candidate)
        updated += 1

    indexes = {item.get("name") for item in inspect(connection).get_indexes("users")}
    if "ix_users_username" not in indexes:
        connection.execute(
            sa.text("CREATE UNIQUE INDEX ix_users_username ON users (username)")
        )
    return added_column, updated


def main() -> None:
    with engine.begin() as connection:
        added_column, updated = upgrade(connection)
    print(f"Username schema ready (column_added={added_column}, users_backfilled={updated})")


if __name__ == "__main__":
    main()
