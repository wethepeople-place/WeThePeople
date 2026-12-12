"""Contracts for the additive production username migration."""

import sqlalchemy as sa

from jobs.migrate_usernames import upgrade


def test_username_migration_backfills_unique_stable_handles():
    engine = sa.create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(sa.text(
            "CREATE TABLE users (id INTEGER PRIMARY KEY, display_name VARCHAR(255))"
        ))
        connection.execute(sa.text(
            "INSERT INTO users (id, display_name) VALUES "
            "(1, 'Same Name'), (2, 'Same Name'), (3, NULL)"
        ))

        added, updated = upgrade(connection)
        assert added is True
        assert updated == 3
        rows = connection.execute(
            sa.text("SELECT id, username FROM users ORDER BY id")
        ).mappings().all()
        assert rows[0]["username"] == "same_name"
        assert rows[1]["username"] == "same_name_2"
        assert rows[2]["username"] == "member"

        added_again, updated_again = upgrade(connection)
        assert added_again is False
        assert updated_again == 0
