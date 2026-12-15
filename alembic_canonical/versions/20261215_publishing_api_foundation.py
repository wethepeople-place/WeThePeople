"""Add disabled Publishing API partner and delivery persistence.

Revision ID: canonical_publishing_api_foundation_025
Revises: canonical_system_source_controls_024
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_publishing_api_foundation_025"
down_revision = "canonical_system_source_controls_024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "publishing_partners",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("slug", sa.String(length=64), nullable=False),
        sa.Column("display_name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column(
            "approved_by_user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("slug", name="uq_publishing_partners_slug"),
        sa.CheckConstraint(
            "status IN ('pending','approved','suspended','revoked')",
            name="ck_publishing_partner_status",
        ),
    )
    op.create_index("ix_publishing_partners_slug", "publishing_partners", ["slug"])
    op.create_index("ix_publishing_partners_status", "publishing_partners", ["status"])
    op.create_index(
        "ix_publishing_partners_approved_by_user_id",
        "publishing_partners",
        ["approved_by_user_id"],
    )

    op.create_table(
        "publishing_oauth_clients",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "partner_id",
            sa.String(length=36),
            sa.ForeignKey("publishing_partners.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("client_secret_hash", sa.String(length=255), nullable=False),
        sa.Column("redirect_uris", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("allowed_scopes", sa.Text(), nullable=False),
        sa.Column("grant_types", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="disabled"),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("client_id", name="uq_publishing_oauth_clients_client_id"),
        sa.CheckConstraint(
            "status IN ('disabled','active','revoked')",
            name="ck_publishing_oauth_client_status",
        ),
        sa.CheckConstraint(
            "client_secret_hash <> ''",
            name="ck_publishing_oauth_client_secret_hash",
        ),
    )
    for column in ("partner_id", "client_id", "status"):
        op.create_index(
            f"ix_publishing_oauth_clients_{column}",
            "publishing_oauth_clients",
            [column],
        )

    op.create_table(
        "publishing_idempotency_records",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "partner_id",
            sa.String(length=36),
            sa.ForeignKey("publishing_partners.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="processing"),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("response_body", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "partner_id",
            "operation",
            "key_hash",
            name="uq_publishing_idempotency_partner_operation_key",
        ),
        sa.CheckConstraint(
            "status IN ('processing','completed','failed')",
            name="ck_publishing_idempotency_status",
        ),
        sa.CheckConstraint(
            "response_status IS NULL OR response_status BETWEEN 100 AND 599",
            name="ck_publishing_idempotency_response_status",
        ),
    )
    for column in ("partner_id", "status", "expires_at"):
        op.create_index(
            f"ix_publishing_idempotency_records_{column}",
            "publishing_idempotency_records",
            [column],
        )

    op.create_table(
        "publishing_webhook_subscriptions",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "partner_id",
            sa.String(length=36),
            sa.ForeignKey("publishing_partners.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("target_url", sa.String(length=2048), nullable=False),
        sa.Column("event_types", sa.Text(), nullable=False),
        sa.Column("signing_key_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="disabled"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "partner_id", "target_url", name="uq_publishing_webhook_partner_url"
        ),
        sa.CheckConstraint(
            "status IN ('disabled','active','revoked')",
            name="ck_publishing_webhook_subscription_status",
        ),
        sa.CheckConstraint(
            "signing_key_version BETWEEN 1 AND 1000000",
            name="ck_publishing_webhook_signing_key_version",
        ),
    )
    for column in ("partner_id", "status"):
        op.create_index(
            f"ix_publishing_webhook_subscriptions_{column}",
            "publishing_webhook_subscriptions",
            [column],
        )

    op.create_table(
        "publishing_webhook_deliveries",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "subscription_id",
            sa.String(length=36),
            sa.ForeignKey("publishing_webhook_subscriptions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("response_status", sa.Integer(), nullable=True),
        sa.Column("failure_code", sa.String(length=100), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "subscription_id", "event_id", name="uq_publishing_webhook_delivery_event"
        ),
        sa.CheckConstraint(
            "status IN ('pending','delivering','retrying','delivered','dead')",
            name="ck_publishing_webhook_delivery_status",
        ),
        sa.CheckConstraint(
            "attempt_count BETWEEN 0 AND 20",
            name="ck_publishing_webhook_delivery_attempts",
        ),
        sa.CheckConstraint(
            "response_status IS NULL OR response_status BETWEEN 100 AND 599",
            name="ck_publishing_webhook_delivery_response_status",
        ),
    )
    for column in ("subscription_id", "event_type", "status", "next_attempt_at"):
        op.create_index(
            f"ix_publishing_webhook_deliveries_{column}",
            "publishing_webhook_deliveries",
            [column],
        )


def downgrade() -> None:
    op.drop_table("publishing_webhook_deliveries")
    op.drop_table("publishing_webhook_subscriptions")
    op.drop_table("publishing_idempotency_records")
    op.drop_table("publishing_oauth_clients")
    op.drop_table("publishing_partners")
