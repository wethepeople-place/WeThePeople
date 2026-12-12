"""Create and populate the durable government system-event ledger."""

from __future__ import annotations

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.government_system_events import backfill_government_events
from services.influence_system_events import backfill_donation_events


def main() -> None:
    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        government_result = backfill_government_events(
            db,
            candidate_limit=2500,
            backfill_status="backfilled",
        )
        donation_result = backfill_donation_events(
            db,
            candidate_limit=1000,
            backfill_status="backfilled",
        )
    finally:
        db.close()
    print(
        "Government system events ready "
        f"(scanned={government_result.scanned}, published={government_result.published}, "
        f"suppressed={government_result.suppressed}); "
        "donation system events ready "
        f"(scanned={donation_result.scanned}, published={donation_result.published}, "
        f"suppressed={donation_result.suppressed})"
    )


if __name__ == "__main__":
    main()

