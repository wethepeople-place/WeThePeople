"""Create and populate the durable government system-event ledger."""

from __future__ import annotations

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.government_system_events import backfill_government_events


def main() -> None:
    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        result = backfill_government_events(
            db,
            candidate_limit=2500,
            backfill_status="backfilled",
        )
    finally:
        db.close()
    print(
        "Government system events ready "
        f"(scanned={result.scanned}, published={result.published}, suppressed={result.suppressed})"
    )


if __name__ == "__main__":
    main()
