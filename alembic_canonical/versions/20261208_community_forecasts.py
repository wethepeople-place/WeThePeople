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
    op.add_column("forecast_markets", sa.Column("topic_slug", sa.String(length=100), nullable=True))
    op.add_column("forecast_markets", sa.Column("resolves_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("forecast_markets", sa.Column("resolution_criteria", sa.Text(), nullable=True))
    op.add_column("forecast_markets", sa.Column("background_url", sa.String(length=500), nullable=True))
    op.add_column("forecast_markets", sa.Column("created_by_user_id", sa.Integer(), nullable=True))
    op.add_column("forecast_markets", sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True))
    op.add_column("forecast_markets", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("forecast_markets", sa.Column("review_reason", sa.Text(), nullable=True))
    op.create_foreign_key("fk_forecast_markets_creator", "forecast_markets", "users", ["created_by_user_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_forecast_markets_reviewer", "forecast_markets", "users", ["reviewed_by_user_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_forecast_markets_topic_slug", "forecast_markets", ["topic_slug"])
    op.create_index("ix_forecast_markets_created_by_user_id", "forecast_markets", ["created_by_user_id"])
    op.drop_constraint("ck_forecast_market_type", "forecast_markets", type_="check")
    op.drop_constraint("ck_forecast_market_status", "forecast_markets", type_="check")
    op.create_check_constraint("ck_forecast_market_type", "forecast_markets", "market_type IN ('bill','election','community')")
    op.create_check_constraint("ck_forecast_market_status", "forecast_markets", "status IN ('pending','open','locked','resolved','void','rejected')")


def downgrade() -> None:
    op.execute("DELETE FROM forecast_markets WHERE market_type = 'community'")
    op.drop_constraint("ck_forecast_market_status", "forecast_markets", type_="check")
    op.drop_constraint("ck_forecast_market_type", "forecast_markets", type_="check")
    op.create_check_constraint("ck_forecast_market_type", "forecast_markets", "market_type IN ('bill','election')")
    op.create_check_constraint("ck_forecast_market_status", "forecast_markets", "status IN ('open','locked','resolved','void')")
    op.drop_index("ix_forecast_markets_created_by_user_id", table_name="forecast_markets")
    op.drop_index("ix_forecast_markets_topic_slug", table_name="forecast_markets")
    op.drop_constraint("fk_forecast_markets_reviewer", "forecast_markets", type_="foreignkey")
    op.drop_constraint("fk_forecast_markets_creator", "forecast_markets", type_="foreignkey")
    for column in ("review_reason", "reviewed_at", "reviewed_by_user_id", "created_by_user_id", "background_url", "resolution_criteria", "resolves_at", "topic_slug"):
        op.drop_column("forecast_markets", column)
