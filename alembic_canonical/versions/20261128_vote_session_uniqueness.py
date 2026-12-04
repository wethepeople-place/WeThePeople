"""make vote roll-call uniqueness session-aware

Revision ID: canonical_vote_session_004
Revises: canonical_external_forecasts_003
Create Date: 2026-11-28
"""

import sqlalchemy as sa
from alembic import op


revision = "canonical_vote_session_004"
down_revision = "canonical_external_forecasts_003"
branch_labels = None
depends_on = None

_OLD_CONSTRAINT = "uq_votes_congress_chamber_roll"
_NEW_CONSTRAINT = "uq_votes_congress_chamber_session_roll"


def _unique_constraint_names(*, offline_default: str) -> set[str]:
    # Alembic's --sql mode uses a MockConnection that cannot be inspected.
    # Use the constraint known to exist at each migration boundary so offline
    # deployment SQL remains deterministic while online reruns stay idempotent.
    if op.get_context().as_sql:
        return {offline_default}
    return {
        constraint["name"]
        for constraint in sa.inspect(op.get_bind()).get_unique_constraints("votes")
        if constraint.get("name")
    }


def upgrade() -> None:
    constraint_names = _unique_constraint_names(offline_default=_OLD_CONSTRAINT)
    if _OLD_CONSTRAINT not in constraint_names and _NEW_CONSTRAINT in constraint_names:
        return

    with op.batch_alter_table("votes") as batch_op:
        if _OLD_CONSTRAINT in constraint_names:
            batch_op.drop_constraint(
                _OLD_CONSTRAINT,
                type_="unique",
            )
        if _NEW_CONSTRAINT not in constraint_names:
            batch_op.create_unique_constraint(
                _NEW_CONSTRAINT,
                ["congress", "chamber", "vote_session", "roll_number"],
            )


def downgrade() -> None:
    constraint_names = _unique_constraint_names(offline_default=_NEW_CONSTRAINT)
    if _NEW_CONSTRAINT not in constraint_names and _OLD_CONSTRAINT in constraint_names:
        return

    with op.batch_alter_table("votes") as batch_op:
        if _NEW_CONSTRAINT in constraint_names:
            batch_op.drop_constraint(
                _NEW_CONSTRAINT,
                type_="unique",
            )
        if _OLD_CONSTRAINT not in constraint_names:
            batch_op.create_unique_constraint(
                _OLD_CONSTRAINT,
                ["congress", "chamber", "roll_number"],
            )
