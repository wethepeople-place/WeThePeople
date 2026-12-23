"""Reconcile the four grouped Phase 3 money-and-influence streams."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal
from services.phase3_influence_system_events import reconcile_phase3_influence_events
from services.system_events import mark_sources_reconciled


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--candidate-limit", type=int, default=500)
    parser.add_argument("--public-limit", type=int, default=2)
    parser.add_argument("--backfill-status", default="live")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        results = reconcile_phase3_influence_events(
            db,
            candidate_limit=max(1, args.candidate_limit),
            public_limit=max(0, args.public_limit),
            backfill_status=args.backfill_status,
        )
        mark_sources_reconciled(db, {
            "stock_act_disclosure",
            "lda_filing",
            "usaspending_award",
            "official_enforcement_action",
        })
        if args.apply:
            db.commit()
        else:
            db.rollback()
        print(json.dumps(results, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

