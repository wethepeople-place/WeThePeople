"""Add private external forecast predictions.

Revision ID: canonical_external_preds_006
Revises: canonical_discussion_images_005
Create Date: 2026-12-02
"""

from alembic import op
import sqlalchemy as sa


revision = "canonical_external_preds_006"
down_revision = "canonical_discussion_images_005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "external_forecast_predictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("external_market_id", sa.Integer(), sa.ForeignKey("external_forecast_markets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("option_key", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("external_market_id", "user_id", name="uq_external_forecast_prediction_user"),
    )
    op.create_index("ix_external_forecast_predictions_external_market_id", "external_forecast_predictions", ["external_market_id"])
    op.create_index("ix_external_forecast_predictions_user_id", "external_forecast_predictions", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_external_forecast_predictions_user_id", table_name="external_forecast_predictions")
    op.drop_index("ix_external_forecast_predictions_external_market_id", table_name="external_forecast_predictions")
    op.drop_table("external_forecast_predictions")
