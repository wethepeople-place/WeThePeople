"""Install and upgrade the user-submitted community agenda proposal tables."""

from __future__ import annotations

from sqlalchemy import inspect, text

from models.civic_models import AgendaProposal, AgendaProposalSupport
from models.database import engine


def upgrade(connection) -> list[str]:
    """Create the tables and add review fields to legacy production installs."""

    AgendaProposal.__table__.create(bind=connection, checkfirst=True)
    AgendaProposalSupport.__table__.create(bind=connection, checkfirst=True)

    columns = {
        str(column["name"])
        for column in inspect(connection).get_columns(AgendaProposal.__tablename__)
    }
    changed: list[str] = []
    if "reviewed_by_user_id" not in columns:
        connection.execute(text(
            "ALTER TABLE agenda_proposals "
            "ADD COLUMN reviewed_by_user_id INTEGER "
            "REFERENCES users(id) ON DELETE SET NULL"
        ))
        changed.append("reviewed_by_user_id")
    if "reviewed_at" not in columns:
        connection.execute(text(
            "ALTER TABLE agenda_proposals ADD COLUMN reviewed_at DATETIME"
        ))
        changed.append("reviewed_at")

    connection.execute(text(
        "CREATE INDEX IF NOT EXISTS "
        "ix_agenda_proposals_reviewed_by_user_id "
        "ON agenda_proposals (reviewed_by_user_id)"
    ))
    return changed


def main() -> None:
    with engine.begin() as connection:
        changed = upgrade(connection)
    print(f"Community agenda proposal tables ready (changed={changed})")


if __name__ == "__main__":
    main()
