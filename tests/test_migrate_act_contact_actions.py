import sqlalchemy as sa

from jobs.migrate_act_contact_actions import upgrade


def test_act_contact_production_migration_is_idempotent():
    database = sa.create_engine("sqlite://")
    with database.begin() as connection:
        connection.execute(
            sa.text(
                """
                CREATE TABLE tracked_members (
                    person_id TEXT PRIMARY KEY,
                    bioguide_id TEXT NOT NULL,
                    is_active BOOLEAN NOT NULL
                )
                """
            )
        )
        connection.execute(
            sa.text(
                """
                CREATE TABLE official_office_contacts (
                    id INTEGER PRIMARY KEY,
                    person_id TEXT NOT NULL,
                    office_type TEXT NOT NULL,
                    label TEXT NOT NULL,
                    phone TEXT,
                    contact_url TEXT,
                    address TEXT,
                    source_url TEXT NOT NULL,
                    source_publisher TEXT NOT NULL,
                    verification_status TEXT NOT NULL,
                    retrieved_at DATETIME NOT NULL,
                    verified_at DATETIME NOT NULL,
                    created_at DATETIME NOT NULL,
                    updated_at DATETIME NOT NULL,
                    CONSTRAINT ck_official_contact_type
                        CHECK (office_type IN ('washington','district','state','contact_form'))
                )
                """
            )
        )
        connection.execute(
            sa.text(
                """
                INSERT INTO tracked_members (person_id, bioguide_id, is_active)
                VALUES
                    ('andy_harris', 'H001052', TRUE),
                    ('chris_van_hollen', 'V000128', TRUE),
                    ('angela_alsobrooks', 'A000382', TRUE),
                    ('morgan_mcgarvey', 'M001220', TRUE)
                """
            )
        )

        assert upgrade(connection) == (True, 11)
        assert connection.execute(
            sa.text(
                """
                SELECT COUNT(*)
                FROM official_office_contacts
                WHERE person_id = 'chris_van_hollen'
                  AND office_type IN ('contact_form', 'meeting_request')
                """
            )
        ).scalar_one() == 2
        assert connection.execute(
            sa.text(
                """
                SELECT contact_url
                FROM official_office_contacts
                WHERE person_id = 'morgan_mcgarvey'
                  AND office_type = 'contact_form'
                """
            )
        ).scalar_one() == "https://mcgarvey.house.gov/contact/email-me"
        assert upgrade(connection) == (False, 0)

