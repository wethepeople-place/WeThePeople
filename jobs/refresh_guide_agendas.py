"""Refresh the Civic Guide's agenda freshness index from canonical data.

Source-specific jobs keep Congress, votes, jobs, and other datasets current.
This job runs after those syncs and records one bounded snapshot per agenda so
the Guide can report freshness while still querying live rows at answer time.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import func

from models.database import Bill, SessionLocal
from models.issue_models import (
    AgendaGuideSnapshot,
    EvidenceSeries,
    Issue,
    IssueBill,
    VideoIssue,
)
from services.issue_connections import matched_bills_query


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def refresh_agenda_snapshots(db) -> dict[str, int]:
    now = utcnow()
    counts = {"agendas": 0, "bills": 0, "evidence_series": 0, "videos": 0}
    issues = (
        db.query(Issue)
        .filter(Issue.slug != "uncategorized")
        .order_by(Issue.slug.asc())
        .all()
    )

    for issue in issues:
        explicit_ids = {
            value for value, in db.query(IssueBill.bill_id)
            .filter(IssueBill.issue_slug == issue.slug)
            .all()
        }
        automatic_ids = {
            value for value, in matched_bills_query(db, issue.slug)
            .with_entities(Bill.bill_id)
            .all()
        }
        bill_ids = explicit_ids | automatic_ids
        bills = (
            db.query(Bill)
            .filter(Bill.bill_id.in_(bill_ids))
            .order_by(Bill.latest_action_date.desc(), Bill.introduced_date.desc())
            .limit(50)
            .all()
            if bill_ids
            else []
        )
        evidence_count = (
            db.query(func.count(EvidenceSeries.id))
            .filter(EvidenceSeries.issue_slug == issue.slug)
            .scalar()
            or 0
        )
        video_count = (
            db.query(func.count(VideoIssue.video_id))
            .filter(VideoIssue.issue_slug == issue.slug)
            .scalar()
            or 0
        )
        latest_action = next(
            (
                bill.latest_action_date
                for bill in bills
                if bill.latest_action_date is not None
            ),
            None,
        )
        payload = {
            "issue_slug": issue.slug,
            "title": issue.title,
            "bill_ids": [bill.bill_id for bill in bills[:25]],
            "bill_count": len(bill_ids),
            "evidence_series_count": int(evidence_count),
            "video_count": int(video_count),
            "refreshed_at": now.isoformat(),
        }

        snapshot = db.get(AgendaGuideSnapshot, issue.slug)
        if snapshot is None:
            snapshot = AgendaGuideSnapshot(issue_slug=issue.slug)
            db.add(snapshot)
        snapshot.snapshot_json = json.dumps(payload, sort_keys=True)
        snapshot.bill_count = len(bill_ids)
        snapshot.evidence_series_count = int(evidence_count)
        snapshot.video_count = int(video_count)
        snapshot.latest_bill_action_at = latest_action
        snapshot.refreshed_at = now

        counts["agendas"] += 1
        counts["bills"] += len(bill_ids)
        counts["evidence_series"] += int(evidence_count)
        counts["videos"] += int(video_count)

    db.commit()
    return counts


def main() -> int:
    db = SessionLocal()
    try:
        counts = refresh_agenda_snapshots(db)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    print(json.dumps({"status": "success", **counts}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
