"""Add moderated ACT petitions, signatures, organizers, and updates.

Revision ID: canonical_act_petitions_027
Revises: canonical_message_policy_everyone_026
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_act_petitions_027"
down_revision = "canonical_message_policy_everyone_026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "petitions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("organizer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("issue_slug", sa.String(length=100), sa.ForeignKey("issues.slug", ondelete="SET NULL"), nullable=True),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("summary", sa.String(length=500), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("requested_action", sa.Text(), nullable=False),
        sa.Column("target_name", sa.String(length=200), nullable=False),
        sa.Column("target_kind", sa.String(length=30), nullable=False),
        sa.Column("target_url", sa.String(length=500), nullable=True),
        sa.Column("geography", sa.String(length=120), nullable=True),
        sa.Column("scope", sa.String(length=20), nullable=False),
        sa.Column("signature_goal", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("deadline", sa.Date(), nullable=True),
        sa.Column("video_url", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="open"),
        sa.Column("moderation_status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("target_kind IN ('official','agency','government_body','institution','company','other')", name="ck_petition_target_kind"),
        sa.CheckConstraint("scope IN ('local','state','federal','national')", name="ck_petition_scope"),
        sa.CheckConstraint("status IN ('open','delivered','response_received','won','partially_won','closed')", name="ck_petition_status"),
        sa.CheckConstraint("moderation_status IN ('pending','published','hidden')", name="ck_petition_moderation"),
        sa.CheckConstraint("signature_goal BETWEEN 10 AND 10000000", name="ck_petition_signature_goal"),
    )
    for column in ("organizer_id", "issue_slug", "target_name", "target_kind", "scope", "deadline", "status", "moderation_status", "created_at"):
        op.create_index(f"ix_petitions_{column}", "petitions", [column])

    op.create_table(
        "petition_signatures",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("petition_id", sa.Integer(), sa.ForeignKey("petitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("display_publicly", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("petition_id", "user_id", name="uq_petition_signature"),
    )
    op.create_index("ix_petition_signatures_petition_id", "petition_signatures", ["petition_id"])
    op.create_index("ix_petition_signatures_user_id", "petition_signatures", ["user_id"])

    op.create_table(
        "petition_organizer_memberships",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("petition_id", sa.Integer(), sa.ForeignKey("petitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False, server_default="organizer"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("petition_id", "user_id", name="uq_petition_organizer_member"),
        sa.CheckConstraint("role IN ('owner','organizer')", name="ck_petition_organizer_role"),
        sa.CheckConstraint("status IN ('pending','active','declined','left','removed')", name="ck_petition_organizer_status"),
    )
    op.create_index("ix_petition_organizer_memberships_petition_id", "petition_organizer_memberships", ["petition_id"])
    op.create_index("ix_petition_organizer_memberships_user_id", "petition_organizer_memberships", ["user_id"])
    op.create_index("ix_petition_organizer_memberships_status", "petition_organizer_memberships", ["status"])

    op.create_table(
        "petition_updates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("petition_id", sa.Integer(), sa.ForeignKey("petitions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("author_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("title", sa.String(length=180), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("evidence_url", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('organizer_update','delivery','response','outcome')", name="ck_petition_update_kind"),
    )
    for column in ("petition_id", "author_id", "kind", "created_at"):
        op.create_index(f"ix_petition_updates_{column}", "petition_updates", [column])

    with op.batch_alter_table("act_receipts") as batch:
        batch.drop_constraint("ck_act_receipt_target", type_="check")
        batch.create_check_constraint(
            "ck_act_receipt_target",
            "target_type IN ('video','discussion','issue','bill','vote','representative','solution','activity','circle','petition')",
        )
    with op.batch_alter_table("action_circles") as batch:
        batch.drop_constraint("ck_action_circle_target", type_="check")
        batch.create_check_constraint(
            "ck_action_circle_target",
            "target_type IN ('video','discussion','issue','bill','vote','representative','solution','activity','circle','petition')",
        )


def downgrade() -> None:
    with op.batch_alter_table("action_circles") as batch:
        batch.drop_constraint("ck_action_circle_target", type_="check")
        batch.create_check_constraint(
            "ck_action_circle_target",
            "target_type IN ('video','discussion','issue','bill','vote','representative','solution','activity','circle')",
        )
    with op.batch_alter_table("act_receipts") as batch:
        batch.drop_constraint("ck_act_receipt_target", type_="check")
        batch.create_check_constraint(
            "ck_act_receipt_target",
            "target_type IN ('video','discussion','issue','bill','vote','representative','solution','activity','circle')",
        )
    op.drop_table("petition_updates")
    op.drop_table("petition_organizer_memberships")
    op.drop_table("petition_signatures")
    op.drop_table("petitions")
