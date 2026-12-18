from sqlalchemy import create_engine, inspect, text

from jobs.migrate_agenda_proposals import upgrade


def test_upgrade_adds_review_fields_to_existing_agenda_proposals_table():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE TABLE agenda_proposals (
                id INTEGER PRIMARY KEY,
                slug VARCHAR(100) NOT NULL UNIQUE,
                author_id INTEGER NOT NULL,
                source_post_id INTEGER,
                title VARCHAR(120) NOT NULL,
                summary VARCHAR(500) NOT NULL,
                status VARCHAR(20) NOT NULL,
                support_count INTEGER NOT NULL DEFAULT 0,
                approved_issue_slug VARCHAR(100),
                duplicate_of_id INTEGER,
                review_note VARCHAR(1000),
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """))

        changed = upgrade(connection)

        assert changed == ["reviewed_by_user_id", "reviewed_at"]
        columns = {
            column["name"]
            for column in inspect(connection).get_columns("agenda_proposals")
        }
        assert "reviewed_by_user_id" in columns
        assert "reviewed_at" in columns
        indexes = {
            index["name"]
            for index in inspect(connection).get_indexes("agenda_proposals")
        }
        assert "ix_agenda_proposals_reviewed_by_user_id" in indexes
        assert upgrade(connection) == []
