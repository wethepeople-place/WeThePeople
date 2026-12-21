"""Add verified official message and meeting-request actions.

Revision ID: canonical_act_contact_actions_002
Revises: canonical_video_dislikes_009
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_act_contact_actions_002"
down_revision = "canonical_video_dislikes_009"
branch_labels = None
depends_on = None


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


def _insert_contact(bind, contact: dict) -> None:
    bind.execute(
        sa.text(
            """
            INSERT INTO official_office_contacts (
                person_id, office_type, label, phone, contact_url, address,
                source_url, source_publisher, verification_status,
                retrieved_at, verified_at, created_at, updated_at
            )
            SELECT
                tm.person_id,
                CAST(:office_type AS VARCHAR(20)),
                CAST(:label AS VARCHAR(200)),
                CAST(:phone AS VARCHAR(30)),
                CAST(:contact_url AS VARCHAR(500)),
                NULL,
                CAST(:source_url AS VARCHAR(500)),
                CAST(:source_publisher AS VARCHAR(200)),
                'verified',
                CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM tracked_members AS tm
            WHERE tm.bioguide_id = CAST(:bioguide_id AS VARCHAR)
              AND tm.is_active = 1
              AND NOT EXISTS (
                  SELECT 1
                  FROM official_office_contacts AS existing
                  WHERE existing.person_id = tm.person_id
                    AND existing.office_type = CAST(:office_type AS VARCHAR(20))
                    AND COALESCE(existing.phone, '') = COALESCE(CAST(:phone AS VARCHAR(30)), '')
                    AND COALESCE(existing.contact_url, '') = COALESCE(CAST(:contact_url AS VARCHAR(500)), '')
              )
            """
        ),
        contact,
    )


def upgrade() -> None:
    with op.batch_alter_table("official_office_contacts") as batch_op:
        batch_op.drop_constraint("ck_official_contact_type", type_="check")
        batch_op.create_check_constraint(
            "ck_official_contact_type",
            "office_type IN ('washington','district','state','contact_form','meeting_request')",
        )

    bind = op.get_bind()
    for contact in CONTACTS:
        _insert_contact(bind, contact)


def downgrade() -> None:
    bind = op.get_bind()
    for contact in CONTACTS:
        bind.execute(
            sa.text(
                """
                DELETE FROM official_office_contacts
                WHERE person_id IN (
                    SELECT person_id FROM tracked_members
                    WHERE bioguide_id = CAST(:bioguide_id AS VARCHAR)
                )
                  AND office_type = CAST(:office_type AS VARCHAR(20))
                  AND COALESCE(phone, '') = COALESCE(CAST(:phone AS VARCHAR(30)), '')
                  AND COALESCE(contact_url, '') = COALESCE(CAST(:contact_url AS VARCHAR(500)), '')
                """
            ),
            contact,
        )

    with op.batch_alter_table("official_office_contacts") as batch_op:
        batch_op.drop_constraint("ck_official_contact_type", type_="check")
        batch_op.create_check_constraint(
            "ck_official_contact_type",
            "office_type IN ('washington','district','state','contact_form')",
        )

