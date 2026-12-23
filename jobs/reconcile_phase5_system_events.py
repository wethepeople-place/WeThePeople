"""Reconcile Phase 5 records into the durable system-event ledger."""

from __future__ import annotations

import argparse
import json

from models.database import SessionLocal, engine
from models.social_models import SystemEvent
from services.phase5_system_events import (
    reconcile_phase5_recall_events,
    reconcile_phase5_sanction_events,
)
from services.phase5_sec_events import reconcile_phase5_sec_filing_events
from services.phase5_emission_events import reconcile_phase5_emission_events
from services.phase5_fara_events import reconcile_phase5_fara_events
from services.system_events import mark_sources_reconciled


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Required safety acknowledgement")
    parser.add_argument("--candidate-limit", type=int, default=500)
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
        recalls = reconcile_phase5_recall_events(
            db,
            candidate_limit=args.candidate_limit,
            public_limit=args.public_limit,
            backfill_status=args.backfill_status,
        )
        sanctions = reconcile_phase5_sanction_events(
            db,
            candidate_limit=min(args.candidate_limit, 500),
            public_limit=args.public_limit,
            backfill_status=args.backfill_status,
        )
        sec_filings = reconcile_phase5_sec_filing_events(
            db,
            candidate_limit=args.candidate_limit,
            public_limit=args.public_limit,
            backfill_status=args.backfill_status,
        )
        emissions = reconcile_phase5_emission_events(
            db,
            candidate_limit=args.candidate_limit,
            public_limit=min(args.public_limit, 2),
            backfill_status=args.backfill_status,
        )
        fara = reconcile_phase5_fara_events(
            db,
            candidate_limit=args.candidate_limit,
            public_limit=min(args.public_limit, 2),
            backfill_status=args.backfill_status,
        )
        mark_sources_reconciled(db, {
            "fda_recall",
            "nhtsa_recall",
            "treasury_ofac",
            "opensanctions",
            "sec_edgar",
            "epa_ghgrp",
            "doj_fara",
        })
        db.commit()
        print(json.dumps({"recalls": recalls, "sanctions": sanctions, "sec_filings": sec_filings, "emissions": emissions, "fara": fara}, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
