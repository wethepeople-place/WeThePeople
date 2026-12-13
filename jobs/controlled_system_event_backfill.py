"""Run the bounded Phase 6 historical backfill."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.controlled_system_event_backfill import run_controlled_backfill


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Commit the reviewed backfill plan")
    parser.add_argument("--candidate-limit", type=int, default=250)
    parser.add_argument("--max-public-per-type", type=int, default=1)
    parser.add_argument("--max-public-total", type=int, default=12)
    args = parser.parse_args()
    if not 1 <= args.candidate_limit <= 1000:
        raise SystemExit("--candidate-limit must be between 1 and 1000")
    if not 0 <= args.max_public_per_type <= 5:
        raise SystemExit("--max-public-per-type must be between 0 and 5")
    if not 0 <= args.max_public_total <= 25:
        raise SystemExit("--max-public-total must be between 0 and 25")

    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        result = run_controlled_backfill(
            db,
            candidate_limit=args.candidate_limit,
            max_public_per_type=args.max_public_per_type,
            max_public_total=args.max_public_total,
        )
        db.commit() if args.apply else db.rollback()
        result["committed"] = bool(args.apply)
        print(json.dumps(result, sort_keys=True, default=str))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

