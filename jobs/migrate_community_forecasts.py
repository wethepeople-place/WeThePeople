"""Install reviewed community-forecast fields on the production database."""

from __future__ import annotations

from alembic.migration import MigrationContext
from alembic.operations import Operations
import sqlalchemy as sa
from sqlalchemy import inspect

from models.database import engine
from models.forecast_models import ForecastMarket


NEW_COLUMNS = {
    "topic_slug": lambda: sa.Column("topic_slug", sa.String(length=100), nullable=True),
    "resolves_at": lambda: sa.Column("resolves_at", sa.DateTime(timezone=True), nullable=True),
    "resolution_criteria": lambda: sa.Column("resolution_criteria", sa.Text(), nullable=True),
    "background_url": lambda: sa.Column("background_url", sa.String(length=500), nullable=True),
    "created_by_user_id": lambda: sa.Column("created_by_user_id", sa.Integer(), nullable=True),
    "reviewed_by_user_id": lambda: sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
    "reviewed_at": lambda: sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    "review_reason": lambda: sa.Column("review_reason", sa.Text(), nullable=True),
}


def _normalized(value: str | None) -> str:
    return "".join((value or "").lower().split())


def upgrade(connection) -> bool:
    inspector = inspect(connection)
    if "forecast_markets" not in inspector.get_table_names():
        ForecastMarket.__table__.create(bind=connection, checkfirst=True)
        return True

    existing_columns = {column["name"] for column in inspector.get_columns("forecast_markets")}
    checks = {item.get("name"): _normalized(item.get("sqltext")) for item in inspector.get_check_constraints("forecast_markets")}
    foreign_keys = {item.get("name") for item in inspector.get_foreign_keys("forecast_markets")}
    indexes = {item.get("name") for item in inspector.get_indexes("forecast_markets")}

    type_is_current = "'community'" in checks.get("ck_forecast_market_type", "")
    status_is_current = "'pending'" in checks.get("ck_forecast_market_status", "") and "'rejected'" in checks.get("ck_forecast_market_status", "")
    missing_columns = [name for name in NEW_COLUMNS if name not in existing_columns]
    needs_change = bool(
        missing_columns
        or not type_is_current
        or not status_is_current
        or "fk_forecast_markets_creator" not in foreign_keys
        or "fk_forecast_markets_reviewer" not in foreign_keys
        or "ix_forecast_markets_topic_slug" not in indexes
        or "ix_forecast_markets_created_by_user_id" not in indexes
    )
    if not needs_change:
        return False

    context = MigrationContext.configure(connection)
    operations = Operations(context)
    recreate = "always" if connection.dialect.name == "sqlite" else "auto"
    with operations.batch_alter_table("forecast_markets", recreate=recreate) as batch_op:
        for name in missing_columns:
            batch_op.add_column(NEW_COLUMNS[name]())
        if "fk_forecast_markets_creator" not in foreign_keys:
            batch_op.create_foreign_key("fk_forecast_markets_creator", "users", ["created_by_user_id"], ["id"], ondelete="SET NULL")
        if "fk_forecast_markets_reviewer" not in foreign_keys:
            batch_op.create_foreign_key("fk_forecast_markets_reviewer", "users", ["reviewed_by_user_id"], ["id"], ondelete="SET NULL")
        if "ix_forecast_markets_topic_slug" not in indexes:
            batch_op.create_index("ix_forecast_markets_topic_slug", ["topic_slug"])
        if "ix_forecast_markets_created_by_user_id" not in indexes:
            batch_op.create_index("ix_forecast_markets_created_by_user_id", ["created_by_user_id"])
        if not type_is_current:
            batch_op.drop_constraint("ck_forecast_market_type", type_="check")
            batch_op.create_check_constraint("ck_forecast_market_type", "market_type IN ('bill','election','community')")
        if not status_is_current:
            batch_op.drop_constraint("ck_forecast_market_status", type_="check")
            batch_op.create_check_constraint("ck_forecast_market_status", "status IN ('pending','open','locked','resolved','void','rejected')")
    return True


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Community forecast schema ready (changed={changed})")


if __name__ == "__main__":
    main()

