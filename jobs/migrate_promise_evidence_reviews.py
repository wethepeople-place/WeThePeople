"""Install the persistent promise evidence review queue."""

from __future__ import annotations

from models.civic_models import PromiseEvidenceReview
from models.database import engine


def upgrade(connection) -> None:
    PromiseEvidenceReview.__table__.create(bind=connection, checkfirst=True)


def main() -> None:
    with engine.begin() as connection:
        upgrade(connection)
    print("Promise evidence review table ready")


if __name__ == "__main__":
    main()
