"""add verified OAuth identities

Revision ID: oauth_identities_001
Revises: admin_suspension_001
Create Date: 2026-12-09
"""

from alembic import op
import sqlalchemy as sa


revision = "oauth_identities_001"
down_revision = "admin_suspension_001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if "oauth_identities" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "oauth_identities",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(length=255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "provider_subject", name="uq_oauth_provider_subject"),
        sa.UniqueConstraint("user_id", "provider", name="uq_oauth_user_provider"),
    )
    op.create_index("ix_oauth_identities_id", "oauth_identities", ["id"], unique=False)
    op.create_index("ix_oauth_identities_user_id", "oauth_identities", ["user_id"], unique=False)
    op.create_index("ix_oauth_identities_provider", "oauth_identities", ["provider"], unique=False)


def downgrade() -> None:
    if "oauth_identities" not in sa.inspect(op.get_bind()).get_table_names():
        return
    op.drop_index("ix_oauth_identities_provider", table_name="oauth_identities")
    op.drop_index("ix_oauth_identities_user_id", table_name="oauth_identities")
    op.drop_index("ix_oauth_identities_id", table_name="oauth_identities")
    op.drop_table("oauth_identities")

