"""Source-backed anomaly detection for system-post candidates.

The production image does not depend on the private wtp-core package. This job
therefore keeps a conservative built-in detector for unusually late
congressional trade disclosures. It compares only dates in the official
financial-disclosure record, labels the result as a review lead, and never
asserts wrongdoing.

Usage:
    python jobs/detect_anomalies.py
    python jobs/detect_anomalies.py --dry-run
    python jobs/detect_anomalies.py --limit 2000
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import (  # noqa: E402
    Anomaly,
    CongressionalTrade,
    SessionLocal,
    TrackedMember,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

DISCLOSURE_REVIEW_DAYS = 45
LOOKBACK_DAYS = 730
DEFAULT_LIMIT = 5000


def _utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _hash(*parts: object) -> str:
    canonical = "|".join(str(part or "").strip().lower() for part in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def detect_late_trade_disclosures(
    db,
    *,
    dry_run: bool = False,
    limit: int = DEFAULT_LIMIT,
    as_of: datetime | None = None,
) -> dict[str, int]:
    """Create idempotent review leads from disclosure and transaction dates."""

    now = _utc(as_of)
    cutoff = (now - timedelta(days=LOOKBACK_DAYS)).date()
    trades = (
        db.query(CongressionalTrade)
        .filter(
            CongressionalTrade.transaction_date.isnot(None),
            CongressionalTrade.disclosure_date.isnot(None),
            CongressionalTrade.disclosure_date >= cutoff,
        )
        .order_by(CongressionalTrade.disclosure_date.desc(), CongressionalTrade.id.desc())
        .limit(max(1, limit))
        .all()
    )
    people = {
        row.person_id: row.display_name
        for row in db.query(TrackedMember.person_id, TrackedMember.display_name).all()
    }

    counts = {"scanned": len(trades), "candidates": 0, "inserted": 0, "existing": 0}
    for trade in trades:
        delay_days = (trade.disclosure_date - trade.transaction_date).days
        if delay_days <= DISCLOSURE_REVIEW_DAYS:
            continue
        counts["candidates"] += 1
        dedupe_hash = _hash("late_trade_disclosure", trade.dedupe_hash)
        if db.query(Anomaly.id).filter(Anomaly.dedupe_hash == dedupe_hash).first():
            counts["existing"] += 1
            continue

        display_name = people.get(trade.person_id) or trade.person_id.replace("_", " ").title()
        asset = trade.ticker or trade.asset_name or "an asset"
        evidence = [{
            "title": "Congressional financial disclosure",
            "trade_id": trade.id,
            "transaction_date": trade.transaction_date.isoformat(),
            "disclosure_date": trade.disclosure_date.isoformat(),
            "days_between_reported_dates": delay_days,
            "transaction_type": trade.transaction_type,
            "asset": asset,
            "amount_range": trade.amount_range,
            "source_url": trade.source_url,
        }]
        if dry_run:
            counts["inserted"] += 1
            continue

        db.add(Anomaly(
            pattern_type="late_trade_disclosure",
            entity_type="person",
            entity_id=trade.person_id,
            entity_name=display_name,
            score=min(10.0, 7.0 + ((delay_days - DISCLOSURE_REVIEW_DAYS) / 45.0) * 3.0),
            title=f"{display_name} disclosed a trade {delay_days} days after the reported transaction date",
            description=(
                f"The source record lists a {trade.transaction_date.isoformat()} transaction date "
                f"and a {trade.disclosure_date.isoformat()} disclosure date for {asset}, "
                f"a gap of {delay_days} days. This automated timing flag is a lead for review "
                "and does not establish a reporting violation or wrongdoing."
            ),
            evidence=json.dumps(evidence, sort_keys=True),
            detected_at=now,
            dedupe_hash=dedupe_hash,
        ))
        counts["inserted"] += 1

    if dry_run:
        db.rollback()
    else:
        db.commit()
    return counts


def main() -> int:
    parser = argparse.ArgumentParser(description="Detect source-backed anomalies in government data")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    args = parser.parse_args()

    db = SessionLocal()
    try:
        result = detect_late_trade_disclosures(db, dry_run=args.dry_run, limit=args.limit)
        logger.info("Anomaly detection complete: %s", json.dumps(result, sort_keys=True))
        print(json.dumps(result, sort_keys=True))
        return 0
    except Exception:
        db.rollback()
        logger.exception("Anomaly detection failed")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
