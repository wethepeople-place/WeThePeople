"""Install the user-submitted community agenda proposal tables."""

from __future__ import annotations

from models.civic_models import AgendaProposal, AgendaProposalSupport
from models.database import engine


def upgrade(connection) -> None:
    AgendaProposal.__table__.create(bind=connection, checkfirst=True)
    AgendaProposalSupport.__table__.create(bind=connection, checkfirst=True)


def main() -> None:
    with engine.begin() as connection:
        upgrade(connection)
    print("Community agenda proposal tables ready")


if __name__ == "__main__":
    main()
