"""Reconcile Phase 7 public signals into the durable system-event ledger."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.phase7_public_signal_events import reconcile_phase7_public_signal_events
from services.system_events import mark_sources_reconciled


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Required safety acknowledgement")
    parser.add_argument("--candidate-limit", type=int, default=500)
    parser.add_argument("--public-limit", type=int, default=1)
    parser.add_argument("--backfill-status", choices=("live", "backfilled"), default="live")
    args = parser.parse_args()
    if not args.apply:
        raise SystemExit("Refusing to write without --apply")
    if not 0 <= args.public_limit <= 3:
        raise SystemExit("--public-limit must be between 0 and 3")
    if not 1 <= args.candidate_limit <= 5000:
        raise SystemExit("--candidate-limit must be between 1 and 5000")

    SystemEvent.__table__.create(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        results = reconcile_phase7_public_signal_events(
            db,
            candidate_limit=args.candidate_limit,
            public_limit=args.public_limit,
            backfill_status=args.backfill_status,
        )
        mark_sources_reconciled(db, {
            "sec_form_4",
            "openfda_adverse_event",
            "cfpb_complaint_database",
            "official_court_record",
        })
        db.commit()
        print(json.dumps(results, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

