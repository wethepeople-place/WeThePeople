"""Add unique public usernames.

Revision ID: canonical_usernames_020
Revises: canonical_direct_messaging_019
"""

from alembic import op
import sqlalchemy as sa

revision = "canonical_usernames_020"
down_revision = "canonical_direct_messaging_019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("username", sa.String(length=30), nullable=True))
    op.create_index("ix_users_username", "users", ["username"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_username", table_name="users")
    op.drop_column("users", "username")
