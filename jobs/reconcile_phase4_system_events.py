"""Reconcile forecast/promise records into the durable event ledger."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.forecast_promise_system_events import reconcile_phase4_events
from services.system_events import mark_sources_reconciled


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Required safety acknowledgement")
    parser.add_argument("--candidate-limit", type=int, default=1000)
    parser.add_argument("--public-limit", type=int, default=3)
    parser.add_argument("--backfill-status", choices=("live", "backfilled"), default="live")
    args = parser.parse_args()
    if not args.apply:
        raise SystemExit("Refusing to write without --apply")
    if not 0 <= args.public_limit <= 10:
        raise SystemExit("--public-limit must be between 0 and 10")
    if not 1 <= args.candidate_limit <= 5000:
        raise SystemExit("--candidate-limit must be between 1 and 5000")

    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        result = reconcile_phase4_events(
            db,
            candidate_limit=args.candidate_limit,
            public_limit=args.public_limit,
            backfill_status=args.backfill_status,
        )
        mark_sources_reconciled(db, {
            "forecast_market",
            "forecast_resolution",
            "external_forecast_market",
            "representative_promise_batch",
        })
        db.commit()
        print(json.dumps(result, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
