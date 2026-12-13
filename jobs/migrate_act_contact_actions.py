"""Idempotently expand and seed official ACT contact actions in production."""

from __future__ import annotations

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from models.database import engine


CONTACTS = (
    {
        "bioguide_id": "M001220",
        "office_type": "washington",
        "label": "Washington, D.C. office",
        "phone": "202-225-5401",
        "contact_url": None,
        "source_url": "https://mcgarvey.house.gov/contact/offices",
        "source_publisher": "Office of Congressman Morgan McGarvey",
    },
    {
        "bioguide_id": "M001220",
        "office_type": "district",
        "label": "Louisville office",
        "phone": "502-582-5129",
        "contact_url": None,
        "source_url": "https://mcgarvey.house.gov/contact/offices",
        "source_publisher": "Office of Congressman Morgan McGarvey",
    },
    {
        "bioguide_id": "M001220",
        "office_type": "contact_form",
        "label": "Official contact form",
        "phone": None,
        "contact_url": "https://mcgarvey.house.gov/contact/email-me",
        "source_url": "https://mcgarvey.house.gov/contact/email-me",
        "source_publisher": "Office of Congressman Morgan McGarvey",
    },
    {
        "bioguide_id": "H001052",
        "office_type": "washington",
        "label": "Washington, D.C. office",
        "phone": "202-225-5311",
        "contact_url": None,
        "source_url": "https://harris.house.gov/contact/offices",
        "source_publisher": "Office of Congressman Andy Harris",
    },
    {
        "bioguide_id": "H001052",
        "office_type": "contact_form",
        "label": "Official contact form",
        "phone": None,
        "contact_url": "https://harris.house.gov/contact",
        "source_url": "https://harris.house.gov/contact",
        "source_publisher": "Office of Congressman Andy Harris",
    },
    {
        "bioguide_id": "V000128",
        "office_type": "washington",
        "label": "Washington, D.C. office",
        "phone": "202-224-4654",
        "contact_url": None,
        "source_url": "https://www.vanhollen.senate.gov/contact",
        "source_publisher": "Office of Senator Chris Van Hollen",
    },
    {
        "bioguide_id": "V000128",
        "office_type": "contact_form",
        "label": "Official contact form",
        "phone": None,
        "contact_url": "https://www.vanhollen.senate.gov/contact/email",
        "source_url": "https://www.vanhollen.senate.gov/contact/email",
        "source_publisher": "Office of Senator Chris Van Hollen",
    },
    {
        "bioguide_id": "V000128",
        "office_type": "meeting_request",
        "label": "Official meeting request",
        "phone": None,
        "contact_url": "https://www.vanhollen.senate.gov/contact/schedule-requests",
        "source_url": "https://www.vanhollen.senate.gov/contact/schedule-requests",
        "source_publisher": "Office of Senator Chris Van Hollen",
    },
    {
        "bioguide_id": "A000382",
        "office_type": "washington",
        "label": "Washington, D.C. office",
        "phone": "202-224-4524",
        "contact_url": None,
        "source_url": "https://www.alsobrooks.senate.gov/contact/",
        "source_publisher": "Office of Senator Angela Alsobrooks",
    },
    {
        "bioguide_id": "A000382",
        "office_type": "contact_form",
        "label": "Official contact form",
        "phone": None,
        "contact_url": "https://www.alsobrooks.senate.gov/contact/get-in-touch/",
        "source_url": "https://www.alsobrooks.senate.gov/contact/get-in-touch/",
        "source_publisher": "Office of Senator Angela Alsobrooks",
    },
    {
        "bioguide_id": "A000382",
        "office_type": "meeting_request",
        "label": "Official meeting request",
        "phone": None,
        "contact_url": "https://www.alsobrooks.senate.gov/services/scheduling-requests/schedule-a-meeting/",
        "source_url": "https://www.alsobrooks.senate.gov/services/scheduling-requests/schedule-a-meeting/",
        "source_publisher": "Office of Senator Angela Alsobrooks",
    },
)


def _allow_meeting_requests(connection: sa.Connection) -> bool:
    inspector = sa.inspect(connection)
    if "official_office_contacts" not in inspector.get_table_names():
        raise RuntimeError("official_office_contacts table is missing")

    constraints = {
        item.get("name"): str(item.get("sqltext") or "")
        for item in inspector.get_check_constraints("official_office_contacts")
    }
    current = constraints.get("ck_official_contact_type", "")
    if "meeting_request" in current:
        return False

    context = MigrationContext.configure(connection)
    operations = Operations(context)
    options = {"recreate": "always"} if connection.dialect.name == "sqlite" else {}
    with operations.batch_alter_table("official_office_contacts", **options) as batch:
        if "ck_official_contact_type" in constraints:
            batch.drop_constraint("ck_official_contact_type", type_="check")
        batch.create_check_constraint(
            "ck_official_contact_type",
            "office_type IN ('washington','district','state','contact_form','meeting_request')",
        )
    return True


def _insert_contact(connection: sa.Connection, contact: dict) -> int:
    result = connection.execute(
        sa.text(
            """
            INSERT INTO official_office_contacts (
                person_id, office_type, label, phone, contact_url, address,
                source_url, source_publisher, verification_status,
                retrieved_at, verified_at, created_at, updated_at
            )
            SELECT
                tm.person_id, :office_type, :label, :phone, :contact_url, NULL,
                :source_url, :source_publisher, 'verified',
                CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM tracked_members AS tm
            WHERE tm.bioguide_id = :bioguide_id
              AND tm.is_active IS TRUE
              AND NOT EXISTS (
                  SELECT 1
                  FROM official_office_contacts AS existing
                  WHERE existing.person_id = tm.person_id
                    AND existing.office_type = :office_type
                    AND COALESCE(existing.phone, '') = COALESCE(:phone, '')
                    AND COALESCE(existing.contact_url, '') = COALESCE(:contact_url, '')
              )
            """
        ),
        contact,
    )
    return max(result.rowcount or 0, 0)


def upgrade(connection: sa.Connection) -> tuple[bool, int]:
    changed_constraint = _allow_meeting_requests(connection)
    inserted = sum(_insert_contact(connection, contact) for contact in CONTACTS)
    return changed_constraint, inserted


def main() -> None:
    with engine.begin() as connection:
        changed_constraint, inserted = upgrade(connection)
    print(
        "ACT contact actions ready "
        f"(constraint_updated={changed_constraint}, contacts_inserted={inserted})"
    )


if __name__ == "__main__":
    main()

