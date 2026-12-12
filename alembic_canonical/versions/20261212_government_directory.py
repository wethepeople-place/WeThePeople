"""Add privacy-safe government directory cache and spend audit.

Revision ID: canonical_government_directory_021
Revises: canonical_usernames_020
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_government_directory_021"
down_revision = "canonical_usernames_020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "civic_address_lookup_cache",
        sa.Column("address_hash", sa.String(length=64), primary_key=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("schema_version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_accessed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("hit_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_index("ix_civic_address_lookup_cache_provider", "civic_address_lookup_cache", ["provider"])
    op.create_index("ix_civic_address_lookup_cache_expires_at", "civic_address_lookup_cache", ["expires_at"])
    op.create_table(
        "civic_provider_lookup_audit",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(length=40), nullable=False),
        sa.Column("address_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("result_count", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('attempted','succeeded','failed')", name="ck_civic_provider_lookup_audit_status"),
    )
    op.create_index("ix_civic_provider_lookup_audit_provider", "civic_provider_lookup_audit", ["provider"])
    op.create_index("ix_civic_provider_lookup_audit_address_hash", "civic_provider_lookup_audit", ["address_hash"])
    op.create_index("ix_civic_provider_lookup_audit_status", "civic_provider_lookup_audit", ["status"])
    op.create_index("ix_civic_provider_lookup_audit_created_at", "civic_provider_lookup_audit", ["created_at"])


def downgrade() -> None:
    op.drop_table("civic_provider_lookup_audit")
    op.drop_table("civic_address_lookup_cache")
