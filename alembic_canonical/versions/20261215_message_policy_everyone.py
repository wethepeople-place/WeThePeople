"""Allow direct messages from everyone when a member opts in.

Revision ID: canonical_message_policy_everyone_026
Revises: canonical_creator_video_imports_025
"""

from alembic import op


revision = "canonical_message_policy_everyone_026"
down_revision = "canonical_creator_video_imports_025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("direct_message_preferences") as batch_op:
        batch_op.drop_constraint("ck_direct_message_preference_policy", type_="check")
        batch_op.create_check_constraint(
            "ck_direct_message_preference_policy",
            "policy IN ('everyone','requests','following','nobody')",
        )


def downgrade() -> None:
    op.execute("UPDATE direct_message_preferences SET policy = 'requests' WHERE policy = 'everyone'")
    with op.batch_alter_table("direct_message_preferences") as batch_op:
        batch_op.drop_constraint("ck_direct_message_preference_policy", type_="check")
        batch_op.create_check_constraint(
            "ck_direct_message_preference_policy",
            "policy IN ('requests','following','nobody')",
        )

