from sqlalchemy import create_engine, inspect

from jobs.migrate_creator_video_uploads import upgrade


def _dependencies(connection) -> None:
    connection.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY)")
    connection.exec_driver_sql("CREATE TABLE issues (slug VARCHAR(100) PRIMARY KEY)")
    connection.exec_driver_sql("CREATE TABLE discussion_posts (id INTEGER PRIMARY KEY)")


def test_creator_video_migration_creates_table_and_is_idempotent():
    database = create_engine("sqlite://")
    with database.begin() as connection:
        _dependencies(connection)

        assert upgrade(connection) == ["creator_video_uploads"]
        columns = {
            column["name"]
            for column in inspect(connection).get_columns("creator_video_uploads")
        }
        assert {
            "ingest_method",
            "source_host",
            "source_url_hash",
            "proposed_agenda_title",
            "proposed_agenda_summary",
        } <= columns
        assert upgrade(connection) == []


def test_creator_video_migration_upgrades_initial_table_shape():
    database = create_engine("sqlite://")
    with database.begin() as connection:
        _dependencies(connection)
        connection.exec_driver_sql(
            """
            CREATE TABLE creator_video_uploads (
                id VARCHAR(36) PRIMARY KEY,
                user_id INTEGER NOT NULL,
                client_upload_id VARCHAR(64) NOT NULL
            )
            """
        )

        assert upgrade(connection) == [
            "ingest_method",
            "source_host",
            "source_url_hash",
            "proposed_agenda_title",
            "proposed_agenda_summary",
        ]
        columns = {
            column["name"]
            for column in inspect(connection).get_columns("creator_video_uploads")
        }
        assert {
            "ingest_method",
            "source_host",
            "source_url_hash",
            "proposed_agenda_title",
            "proposed_agenda_summary",
        } <= columns
        assert upgrade(connection) == []



