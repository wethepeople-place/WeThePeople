"""Add reviewed, user-submitted community forecasts.

Revision ID: canonical_community_forecasts_015
Revises: canonical_promise_community_014
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_community_forecasts_015"
down_revision = "canonical_promise_community_014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Batch mode is a no-op optimization on PostgreSQL and performs the
    # required copy-and-move table rebuild on SQLite, which cannot ALTER
    # foreign-key or check constraints in place.
    with op.batch_alter_table("forecast_markets") as batch_op:
        batch_op.add_column(sa.Column("topic_slug", sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column("resolves_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("resolution_criteria", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("background_url", sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column("created_by_user_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("review_reason", sa.Text(), nullable=True))
        batch_op.create_foreign_key("fk_forecast_markets_creator", "users", ["created_by_user_id"], ["id"], ondelete="SET NULL")
        batch_op.create_foreign_key("fk_forecast_markets_reviewer", "users", ["reviewed_by_user_id"], ["id"], ondelete="SET NULL")
        batch_op.create_index("ix_forecast_markets_topic_slug", ["topic_slug"])
        batch_op.create_index("ix_forecast_markets_created_by_user_id", ["created_by_user_id"])
        batch_op.drop_constraint("ck_forecast_market_type", type_="check")
        batch_op.drop_constraint("ck_forecast_market_status", type_="check")
        batch_op.create_check_constraint("ck_forecast_market_type", "market_type IN ('bill','election','community')")
        batch_op.create_check_constraint("ck_forecast_market_status", "status IN ('pending','open','locked','resolved','void','rejected')")


def downgrade() -> None:
    op.execute("DELETE FROM forecast_markets WHERE market_type = 'community'")
    with op.batch_alter_table("forecast_markets") as batch_op:
        batch_op.drop_constraint("ck_forecast_market_status", type_="check")
        batch_op.drop_constraint("ck_forecast_market_type", type_="check")
        batch_op.create_check_constraint("ck_forecast_market_type", "market_type IN ('bill','election')")
        batch_op.create_check_constraint("ck_forecast_market_status", "status IN ('open','locked','resolved','void')")
        batch_op.drop_index("ix_forecast_markets_created_by_user_id")
        batch_op.drop_index("ix_forecast_markets_topic_slug")
        batch_op.drop_constraint("fk_forecast_markets_reviewer", type_="foreignkey")
        batch_op.drop_constraint("fk_forecast_markets_creator", type_="foreignkey")
        for column in ("review_reason", "reviewed_at", "reviewed_by_user_id", "created_by_user_id", "background_url", "resolution_criteria", "resolves_at", "topic_slug"):
            batch_op.drop_column(column)

