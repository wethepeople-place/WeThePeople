"""Add private one-to-one messaging.

Revision ID: canonical_direct_messaging_019
Revises: canonical_system_events_018
"""

from alembic import op
import sqlalchemy as sa

revision = "canonical_direct_messaging_019"
down_revision = "canonical_system_events_018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "direct_conversations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_low_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_high_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("user_low_id", "user_high_id", name="uq_direct_conversation_pair"),
        sa.CheckConstraint("user_low_id < user_high_id", name="ck_direct_conversation_order"),
        sa.CheckConstraint("status IN ('pending','accepted','declined')", name="ck_direct_conversation_status"),
    )
    op.create_index("ix_direct_conversations_user_low_id", "direct_conversations", ["user_low_id"])
    op.create_index("ix_direct_conversations_user_high_id", "direct_conversations", ["user_high_id"])
    op.create_index("ix_direct_conversations_requester_id", "direct_conversations", ["requester_id"])
    op.create_index("ix_direct_conversations_status", "direct_conversations", ["status"])
    op.create_index("ix_direct_conversations_last_message_at", "direct_conversations", ["last_message_at"])

    op.create_table(
        "direct_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("direct_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sender_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("client_message_id", sa.String(length=64), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("sender_id", "client_message_id", name="uq_direct_message_client_id"),
        sa.CheckConstraint("length(body) BETWEEN 1 AND 4000", name="ck_direct_message_body_length"),
    )
    op.create_index("ix_direct_messages_conversation_id", "direct_messages", ["conversation_id"])
    op.create_index("ix_direct_messages_sender_id", "direct_messages", ["sender_id"])
    op.create_index("ix_direct_messages_created_at", "direct_messages", ["created_at"])

    op.create_table(
        "direct_message_read_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("direct_conversations.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("last_read_message_id", sa.Integer(), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("conversation_id", "user_id", name="uq_direct_message_read_state"),
    )
    op.create_index("ix_direct_message_read_states_conversation_id", "direct_message_read_states", ["conversation_id"])
    op.create_index("ix_direct_message_read_states_user_id", "direct_message_read_states", ["user_id"])

    op.create_table(
        "direct_message_preferences",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("policy", sa.String(length=20), nullable=False, server_default="requests"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("policy IN ('requests','following','nobody')", name="ck_direct_message_preference_policy"),
    )

    op.create_table(
        "direct_message_reports",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reporter_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reported_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("conversation_id", sa.Integer(), sa.ForeignKey("direct_conversations.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("message_id", sa.Integer(), sa.ForeignKey("direct_messages.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("reason", sa.String(length=100), nullable=False),
        sa.Column("details", sa.Text(), nullable=True),
        sa.Column("message_snapshot", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("reporter_id", "message_id", name="uq_direct_message_report"),
        sa.CheckConstraint("status IN ('open','reviewing','resolved','dismissed')", name="ck_direct_message_report_status"),
    )
    op.create_index("ix_direct_message_reports_reporter_id", "direct_message_reports", ["reporter_id"])
    op.create_index("ix_direct_message_reports_reported_user_id", "direct_message_reports", ["reported_user_id"])
    op.create_index("ix_direct_message_reports_conversation_id", "direct_message_reports", ["conversation_id"])
    op.create_index("ix_direct_message_reports_message_id", "direct_message_reports", ["message_id"])
    op.create_index("ix_direct_message_reports_status", "direct_message_reports", ["status"])


def downgrade() -> None:
    op.drop_table("direct_message_reports")
    op.drop_table("direct_message_preferences")
    op.drop_table("direct_message_read_states")
    op.drop_table("direct_messages")
    op.drop_table("direct_conversations")

