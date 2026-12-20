"""Install Hemp & Cannabis and the uncategorized civic intake topic.

Revision ID: canonical_community_agenda_010
Revises: canonical_act_contact_actions_002
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_community_agenda_010"
down_revision = "canonical_act_contact_actions_002"
branch_labels = None
depends_on = None


TOPICS = (
    {
        "slug": "hemp-cannabis",
        "title": "Hemp & Cannabis",
        "summary": (
            "Federal and state policy on hemp, cannabis legalization and decriminalization, "
            "medical access, banking, taxation, public health, criminal justice, and regulation."
        ),
    },
    {
        "slug": "uncategorized",
        "title": "New / Uncategorized",
        "summary": (
            "A temporary home for posts and videos that introduce a civic agenda not yet listed. "
            "Items can be reviewed and moved to a dedicated agenda later."
        ),
    },
)


def upgrade() -> None:
    bind = op.get_bind()
    for topic in TOPICS:
        bind.execute(
            sa.text(
                """
                INSERT INTO issues (slug, title, summary)
                SELECT
                    CAST(:slug AS VARCHAR(100)),
                    CAST(:title AS VARCHAR(300)),
                    CAST(:summary AS TEXT)
                WHERE NOT EXISTS (
                    SELECT 1 FROM issues
                    WHERE slug = CAST(:slug AS VARCHAR(100))
                )
                """
            ),
            topic,
        )
        bind.execute(
            sa.text(
                """
                UPDATE issues
                SET title = CAST(:title AS VARCHAR(300)),
                    summary = COALESCE(summary, CAST(:summary AS TEXT)),
                    updated_at = CURRENT_TIMESTAMP
                WHERE slug = CAST(:slug AS VARCHAR(100))
                """
            ),
            topic,
        )


def downgrade() -> None:
    # Preserve user posts, videos, and later curation that may reference these topics.
    pass


