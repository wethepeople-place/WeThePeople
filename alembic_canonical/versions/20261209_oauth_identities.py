"""Add verified OAuth identities to the canonical schema.

Revision ID: canonical_oauth_identities_016
Revises: canonical_community_forecasts_015
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_oauth_identities_016"
down_revision = "canonical_community_forecasts_015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "oauth_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_oauth_provider_subject",
        ),
        sa.UniqueConstraint(
            "user_id",
            "provider",
            name="uq_oauth_user_provider",
        ),
    )
    op.create_index(
        "ix_oauth_identities_id",
        "oauth_identities",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_oauth_identities_user_id",
        "oauth_identities",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "ix_oauth_identities_provider",
        "oauth_identities",
        ["provider"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_oauth_identities_provider",
        table_name="oauth_identities",
    )
    op.drop_index(
        "ix_oauth_identities_user_id",
        table_name="oauth_identities",
    )
    op.drop_index(
        "ix_oauth_identities_id",
        table_name="oauth_identities",
    )
    op.drop_table("oauth_identities")
