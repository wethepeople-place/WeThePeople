"""Populate Phase 7 source tables from official public data."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import hashlib
import json

from sqlalchemy.orm import Session

from connectors.cfpb_complaints import fetch_complaints
from connectors.scotus_opinions import fetch_slip_opinions
from jobs.sync_insider_trades import sync_institution
from models.court_models import CourtCase, CourtEvent
from models.database import SessionLocal, SourceDocument
from models.finance_models import CFPBComplaint, TrackedInstitution


def _parse_date(value):
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value or "")[:10], "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def _term_for(value: date) -> int:
    year = value.year if value.month >= 10 else value.year - 1
    return year % 100


def sync_insider_sources(db: Session, *, days: int, institution_limit: int) -> dict[str, int]:
    since = datetime.now(timezone.utc).date() - timedelta(days=days)
    query = (
        db.query(TrackedInstitution)
        .filter(
            TrackedInstitution.is_active == 1,
            TrackedInstitution.sec_cik.isnot(None),
            TrackedInstitution.sec_cik != "",
        )
        .order_by(TrackedInstitution.institution_id)
        .limit(institution_limit)
    )
    institutions = query.all()
    inserted = 0
    failed = 0
    for institution in institutions:
        try:
            inserted += sync_institution(db, institution, since)
        except Exception:
            db.rollback()
            failed += 1
    return {"institutions": len(institutions), "inserted": inserted, "failed": failed}


def sync_cfpb_sources(
    db: Session,
    *,
    days: int,
    institution_limit: int,
    per_institution_limit: int,
) -> dict[str, int]:
    received_min = datetime.now(timezone.utc).date() - timedelta(days=days)
    institutions = (
        db.query(TrackedInstitution)
        .filter(
            TrackedInstitution.is_active == 1,
            TrackedInstitution.cfpb_company_name.isnot(None),
            TrackedInstitution.cfpb_company_name != "",
        )
        .order_by(TrackedInstitution.institution_id)
        .limit(institution_limit)
        .all()
    )
    inserted = 0
    fetched = 0
    failed = 0
    for institution in institutions:
        try:
            result = fetch_complaints(
                institution.cfpb_company_name,
                size=per_institution_limit,
                date_received_min=received_min,
            )
            complaints = result.get("complaints", [])
            fetched += len(complaints)
            existing_ids = {
                row[0]
                for row in db.query(CFPBComplaint.complaint_id).filter(
                    CFPBComplaint.complaint_id.in_([
                        str(item.get("complaint_id"))
                        for item in complaints
                        if item.get("complaint_id")
                    ])
                ).all()
            }
            for item in complaints:
                complaint_id = str(item.get("complaint_id") or "")
                received = _parse_date(item.get("date_received"))
                if not complaint_id or complaint_id in existing_ids or received is None:
                    continue
                db.add(CFPBComplaint(
                    institution_id=institution.institution_id,
                    complaint_id=complaint_id,
                    date_received=received,
                    product=item.get("product"),
                    sub_product=item.get("sub_product"),
                    issue=item.get("issue"),
                    sub_issue=item.get("sub_issue"),
                    company_response=item.get("company_response"),
                    timely_response=item.get("timely_response"),
                    consumer_disputed=item.get("consumer_disputed"),
                    complaint_narrative=None,
                    state=item.get("state"),
                ))
                existing_ids.add(complaint_id)
                inserted += 1
            db.commit()
        except Exception:
            db.rollback()
            failed += 1
    return {"institutions": len(institutions), "fetched": fetched, "inserted": inserted, "failed": failed}


def sync_scotus_sources(db: Session, *, term: int) -> dict[str, int]:
    opinions = fetch_slip_opinions(term)
    now = datetime.now(timezone.utc)
    inserted_cases = 0
    inserted_events = 0
    for opinion in opinions:
        source = db.query(SourceDocument).filter_by(url=opinion["document_url"]).first()
        if source is None:
            source = SourceDocument(
                url=opinion["document_url"],
                publisher="Supreme Court of the United States",
                retrieved_at=now,
                content_hash=opinion["identity"],
            )
            db.add(source)
            db.flush()
        else:
            source.retrieved_at = now
            source.content_hash = opinion["identity"]

        case_id = f"scotus-{term:02d}-{hashlib.sha256(opinion['docket_number'].encode('utf-8')).hexdigest()[:24]}"
        case = db.query(CourtCase).filter_by(case_id=case_id).first()
        if case is None:
            case = CourtCase(
                case_id=case_id,
                case_name=opinion["case_name"],
                court_name="Supreme Court of the United States",
                jurisdiction="federal",
                docket_number=opinion["docket_number"],
                filed_date=opinion["decision_date"],
                procedural_status="decided",
                disposition="Opinion issued",
                docket_url=opinion["document_url"],
                source_id=source.id,
                last_verified_at=now,
            )
            db.add(case)
            db.flush()
            inserted_cases += 1
        else:
            case.case_name = opinion["case_name"]
            case.procedural_status = "decided"
            case.disposition = "Opinion issued"
            case.docket_url = opinion["document_url"]
            case.source_id = source.id
            case.last_verified_at = now

        event = db.query(CourtEvent).filter_by(
            case_id=case_id,
            event_date=opinion["decision_date"],
            event_type="decision",
            document_url=opinion["document_url"],
        ).first()
        if event is None:
            db.add(CourtEvent(
                case_id=case_id,
                event_date=opinion["decision_date"],
                event_type="decision",
                assertion_kind="decision",
                summary=f"The Supreme Court issued its opinion in {opinion['case_name']}.",
                document_url=opinion["document_url"],
                source_id=source.id,
            ))
            inserted_events += 1
    db.commit()
    return {"fetched": len(opinions), "cases_inserted": inserted_cases, "events_inserted": inserted_events}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Required safety acknowledgement")
    parser.add_argument("--insider-days", type=int, default=180)
    parser.add_argument("--complaint-days", type=int, default=84)
    parser.add_argument("--institution-limit", type=int, default=25)
    parser.add_argument("--cfpb-limit", type=int, default=2000)
    parser.add_argument("--term", type=int, default=None)
    args = parser.parse_args()
    if not args.apply:
        raise SystemExit("Refusing to write without --apply")
    if not 1 <= args.institution_limit <= 100:
        raise SystemExit("--institution-limit must be between 1 and 100")
    if not 1 <= args.cfpb_limit <= 10000:
        raise SystemExit("--cfpb-limit must be between 1 and 10000")
    if not 7 <= args.insider_days <= 730 or not 14 <= args.complaint_days <= 365:
        raise SystemExit("source windows are outside the allowed bounds")

    db = SessionLocal()
    try:
        results = {
            "insider_trades": sync_insider_sources(
                db, days=args.insider_days, institution_limit=args.institution_limit,
            ),
            "consumer_complaints": sync_cfpb_sources(
                db,
                days=args.complaint_days,
                institution_limit=args.institution_limit,
                per_institution_limit=args.cfpb_limit,
            ),
            "scotus_opinions": sync_scotus_sources(
                db, term=args.term if args.term is not None else _term_for(datetime.now(timezone.utc).date()),
            ),
        }
        print(json.dumps(results, sort_keys=True))
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()

