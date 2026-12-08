from sqlalchemy import create_engine, inspect, text

from jobs.migrate_community_forecasts import upgrade


def test_upgrade_installs_community_forecast_schema_and_is_idempotent():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id INTEGER PRIMARY KEY)"))
        connection.execute(text("""
            CREATE TABLE forecast_markets (
                id INTEGER PRIMARY KEY,
                market_type VARCHAR(20) NOT NULL,
                subject_id VARCHAR(255) NOT NULL,
                question VARCHAR(500) NOT NULL,
                options_json JSON NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'open',
                closes_at DATETIME NOT NULL,
                source_url VARCHAR(500) NOT NULL,
                resolved_option VARCHAR(120),
                resolution_source_url VARCHAR(500),
                resolution_reason TEXT,
                resolved_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                resolved_at DATETIME,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT uq_forecast_market_subject UNIQUE (market_type, subject_id),
                CONSTRAINT ck_forecast_market_type CHECK (market_type IN ('bill','election')),
                CONSTRAINT ck_forecast_market_status CHECK (status IN ('open','locked','resolved','void'))
            )
        """))
        connection.execute(text("CREATE INDEX ix_forecast_markets_market_type ON forecast_markets (market_type)"))
        connection.execute(text("CREATE INDEX ix_forecast_markets_subject_id ON forecast_markets (subject_id)"))
        connection.execute(text("CREATE INDEX ix_forecast_markets_status ON forecast_markets (status)"))
        connection.execute(text("CREATE INDEX ix_forecast_markets_closes_at ON forecast_markets (closes_at)"))

        assert upgrade(connection) is True
        assert upgrade(connection) is False
        connection.execute(text("""
            INSERT INTO forecast_markets
                (market_type, subject_id, question, options_json, status, closes_at, source_url, topic_slug)
            VALUES
                ('community', 'community-test', 'Will this work?', '[\"yes\",\"no\"]', 'pending', '2027-01-01', 'https://example.com', 'economy')
        """))

        migrated = inspect(connection)
        columns = {item["name"] for item in migrated.get_columns("forecast_markets")}
        assert set(("topic_slug", "resolves_at", "resolution_criteria", "background_url", "created_by_user_id", "reviewed_by_user_id", "reviewed_at", "review_reason")) <= columns
        assert {item["name"] for item in migrated.get_indexes("forecast_markets")} >= {
            "ix_forecast_markets_topic_slug",
            "ix_forecast_markets_created_by_user_id",
        }
        assert {item["name"] for item in migrated.get_foreign_keys("forecast_markets")} >= {
            "fk_forecast_markets_creator",
            "fk_forecast_markets_reviewer",
        }

