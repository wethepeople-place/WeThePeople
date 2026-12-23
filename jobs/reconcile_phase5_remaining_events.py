"""Reconcile the remaining Phase 5 accountability event streams."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal
from services.phase5_remaining_system_events import reconcile_phase5_remaining_events
from services.system_events import mark_sources_reconciled


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--candidate-limit", type=int, default=250)
    parser.add_argument("--public-limit", type=int, default=1)
    parser.add_argument("--backfill-status", default="live")
    args = parser.parse_args()
    db = SessionLocal()
    try:
        results = reconcile_phase5_remaining_events(
            db,
            candidate_limit=max(1, args.candidate_limit),
            public_limit=max(0, args.public_limit),
            backfill_status=args.backfill_status,
        )
        mark_sources_reconciled(db, {
            "regulations_gov_comment",
            "openstates_bill_action",
            "internal_anomaly_detector",
            "closed_loop_analysis",
        })
        db.commit() if args.apply else db.rollback()
        print(json.dumps(results, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

