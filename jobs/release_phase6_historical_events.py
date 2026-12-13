"""Run the bounded Phase 6 historical system-event release."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal, engine
from models.phase6_models import SystemEventBackfillRelease
from models.social_models import SystemEvent
from services.phase6_historical_backfill import Phase6BackfillPolicy, run_phase6_historical_backfill


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Apply the release; otherwise produce a read-only plan")
    parser.add_argument("--total-limit", type=int, default=3)
    parser.add_argument("--per-type-limit", type=int, default=1)
    parser.add_argument("--daily-limit", type=int, default=3)
    parser.add_argument("--min-importance", type=int, default=60)
    parser.add_argument("--max-age-days", type=int, default=730)
    parser.add_argument("--event-type", action="append", default=[])
    args = parser.parse_args()

    policy = Phase6BackfillPolicy(
        total_limit=args.total_limit,
        per_type_limit=args.per_type_limit,
        daily_limit=args.daily_limit,
        min_importance=args.min_importance,
        max_age_days=args.max_age_days,
        event_types=tuple(args.event_type),
    )
    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    SystemEventBackfillRelease.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        result = run_phase6_historical_backfill(db, policy=policy, apply=args.apply)
        if args.apply:
            db.commit()
        else:
            db.rollback()
        print(json.dumps(result, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
