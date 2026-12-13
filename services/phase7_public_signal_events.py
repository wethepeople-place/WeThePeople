"""Phase 7 public-signal events: trades, safety, complaints, and courts."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import hashlib
from typing import Any

from sqlalchemy.orm import Session

from models.court_models import CourtCase, CourtEvent
from models.finance_models import CFPBComplaint, SECInsiderTrade, TrackedInstitution
from models.health_models import FDAAdverseEvent, TrackedCompany
from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event


PHASE7_EVENT_TYPES = {
    "major_insider_trade",
    "health_safety_alert",
    "consumer_complaint_spike",
    "major_court_event",
}

SEC_SOURCE = "https://www.sec.gov/edgar/search/"
OPENFDA_SOURCE = "https://open.fda.gov/apis/drug/event/"
CFPB_SOURCE = "https://www.consumerfinance.gov/data-research/consumer-complaints/"
COURT_SOURCE = "https://pacer.uscourts.gov/"


def _utc(value: datetime | date | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _hash(*parts: Any) -> str:
    canonical = "|".join(str(part or "").strip().lower() for part in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text(value: Any, limit: int = 600) -> str | None:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}."


def _https(value: Any, fallback: str) -> str:
    candidate = str(value or "").strip()
    return candidate if candidate.startswith("https://") else fallback


def _amount(value: float | None) -> str:
    return f"${float(value or 0):,.0f}"


def _existing_decision(db: Session, event_key: str) -> tuple[str, str | None] | None:
    return db.query(SystemEvent.publish_state, SystemEvent.suppression_reason).filter_by(event_key=event_key).first()


def _decision(
    db: Session,
    event_key: str,
    *,
    material: bool,
    reason: str | None,
    published: int,
    public_limit: int,
) -> tuple[str, str | None, bool, bool]:
    existing = _existing_decision(db, event_key)
    if existing:
        return existing[0], existing[1], False, True
    if not material:
        return "suppressed", reason or "below_materiality_threshold", False, False
    if published < public_limit:
        return "published", None, True, False
    return "suppressed", "batch_density_limit", False, False


def _record_count(counts: dict[str, int], *, existing: bool, public: bool, state: str) -> None:
    counts["scanned"] += 1
    if existing:
        counts["existing"] += 1
    elif public:
        counts["published"] += 1
    elif state == "suppressed":
        counts["suppressed"] += 1


def reconcile_insider_trade_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 1,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    now = _utc(as_of)
    cutoff = now.date() - timedelta(days=180)
    institutions = {
        row.institution_id: row
        for row in db.query(TrackedInstitution).filter(TrackedInstitution.is_active == 1).all()
    }
    rows = (
        db.query(SECInsiderTrade)
        .order_by(SECInsiderTrade.transaction_date.desc(), SECInsiderTrade.id.desc())
        .limit(candidate_limit)
        .all()
    )
    grouped: dict[tuple[str, date, str], list[SECInsiderTrade]] = defaultdict(list)
    for row in rows:
        grouped[(row.institution_id, row.transaction_date, row.filer_name)].append(row)

    candidates = sorted(grouped.items(), key=lambda item: item[0][1], reverse=True)
    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for (institution_id, trade_date, filer_name), trades in candidates:
        institution = institutions.get(institution_id)
        total = sum(abs(float(row.total_value or 0)) for row in trades)
        identity = _hash(institution_id, trade_date, filer_name)
        event_key = f"insider-trade:{identity}"
        source_url = _https(next((row.filing_url for row in trades if row.filing_url), None), SEC_SOURCE)
        material = institution is not None and trade_date >= cutoff and total >= 100_000 and bool(source_url)
        reason = (
            "unmatched_entity" if institution is None
            else "stale_source_record" if trade_date < cutoff
            else "below_materiality_threshold" if total < 100_000
            else "missing_source_url" if not source_url
            else None
        )
        state, suppression, is_public, existing = _decision(
            db, event_key, material=material, reason=reason, published=published, public_limit=public_limit,
        )
        if is_public and not existing:
            published += 1
        _record_count(counts, existing=existing, public=is_public, state=state)
        name = institution.display_name if institution else institution_id
        transaction_types = sorted({str(row.transaction_type or "reported").upper() for row in trades})
        publish_system_event(db, SystemEventDraft(
            event_key=event_key,
            event_type="major_insider_trade",
            source_type="sec_form_4",
            source_record_id=identity,
            source_label="SEC Form 4 filing",
            source_url=source_url,
            occurred_at=_utc(trade_date),
            publish_state=state,
            suppression_reason=suppression,
            backfill_status=backfill_status,
            importance=90 if total >= 5_000_000 else 84 if total >= 1_000_000 else 76,
            issue_slug="government-reform",
            payload={
                "label": "Insider trade disclosure",
                "headline": f"{filer_name} reported {_amount(total)} in {name} transactions",
                "summary": f"SEC Form 4 records show {len(trades)} transaction{'s' if len(trades) != 1 else ''} by {filer_name} involving {name}, with an aggregate reported value of {_amount(total)}. A Form 4 disclosure is required reporting and does not by itself indicate improper trading.",
                "entity_type": "finance",
                "entity_id": institution_id,
                "accountability_path": f"/finance/{institution_id}",
                "transaction_date": trade_date.isoformat(),
                "transaction_types": transaction_types,
                "record_count": len(trades),
                "total_value": total,
                "source_label": "SEC Form 4 filing",
                "source_url": source_url,
                "disclaimer": "A Form 4 disclosure is required reporting and does not by itself indicate improper trading.",
            },
        ))
    return counts


def reconcile_health_safety_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 1,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    now = _utc(as_of)
    cutoff = now.date() - timedelta(days=90)
    companies = {
        row.company_id: row
        for row in db.query(TrackedCompany).filter(TrackedCompany.is_active == 1).all()
    }
    rows = (
        db.query(FDAAdverseEvent)
        .filter(FDAAdverseEvent.serious == 1)
        .order_by(FDAAdverseEvent.receive_date.desc(), FDAAdverseEvent.id.desc())
        .limit(candidate_limit)
        .all()
    )
    grouped: dict[tuple[str, date | None, str], list[FDAAdverseEvent]] = defaultdict(list)
    for row in rows:
        grouped[(row.company_id, row.receive_date, (_text(row.drug_name, 160) or "unspecified product").lower())].append(row)
    candidates = sorted(grouped.items(), key=lambda item: item[0][1] or date.min, reverse=True)
    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for (company_id, received, drug_key), reports in candidates:
        company = companies.get(company_id)
        identity = _hash(company_id, received, drug_key)
        event_key = f"health-alert:{identity}"
        material = company is not None and received is not None and received >= cutoff and len(reports) >= 3
        reason = (
            "unmatched_entity" if company is None
            else "missing_occurrence_date" if received is None
            else "stale_source_record" if received < cutoff
            else "insufficient_cluster_size"
        )
        state, suppression, is_public, existing = _decision(
            db, event_key, material=material, reason=reason, published=published, public_limit=public_limit,
        )
        if is_public and not existing:
            published += 1
        _record_count(counts, existing=existing, public=is_public, state=state)
        name = company.display_name if company else company_id
        drug = _text(reports[0].drug_name, 160) or "an unspecified product"
        outcomes = sorted({_text(row.outcome, 100) for row in reports if _text(row.outcome, 100)})
        reactions = sorted({_text(row.reaction, 180) for row in reports if _text(row.reaction, 180)})[:5]
        publish_system_event(db, SystemEventDraft(
            event_key=event_key,
            event_type="health_safety_alert",
            source_type="openfda_adverse_event",
            source_record_id=identity,
            source_label="FDA adverse-event reports",
            source_url=OPENFDA_SOURCE,
            occurred_at=_utc(received),
            publish_state=state,
            suppression_reason=suppression,
            backfill_status=backfill_status,
            importance=90 if len(reports) >= 10 else 82,
            issue_slug="health-care-reform",
            payload={
                "label": "Health safety signal",
                "headline": f"FDA data includes {len(reports)} serious reports involving {drug}",
                "summary": f"FDA adverse-event data includes {len(reports)} serious reports received on {received.isoformat() if received else 'an unknown date'} involving {drug} and linked in the dataset to {name}. Reports can be incomplete, duplicated, or unrelated to the product; they do not prove the product caused an event.",
                "entity_type": "health",
                "entity_id": company_id,
                "accountability_path": f"/health/{company_id}",
                "report_count": len(reports),
                "drug_name": drug,
                "outcomes": outcomes,
                "reactions": reactions,
                "source_label": "FDA adverse-event reports",
                "source_url": OPENFDA_SOURCE,
                "disclaimer": "Adverse-event reports do not prove that a product caused an event.",
            },
        ))
    return counts


def reconcile_consumer_complaint_events(
    db: Session,
    *,
    candidate_limit: int = 1000,
    public_limit: int = 1,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    now = _utc(as_of)
    cutoff = now.date() - timedelta(days=84)
    institutions = {
        row.institution_id: row
        for row in db.query(TrackedInstitution).filter(TrackedInstitution.is_active == 1).all()
    }
    rows = (
        db.query(CFPBComplaint)
        .filter(CFPBComplaint.date_received >= cutoff)
        .order_by(CFPBComplaint.date_received.desc(), CFPBComplaint.id.desc())
        .limit(candidate_limit)
        .all()
    )
    grouped: dict[tuple[str, str], list[CFPBComplaint]] = defaultdict(list)
    for row in rows:
        grouped[(row.institution_id, _text(row.product, 140) or "Other")].append(row)
    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for (institution_id, product), complaints in sorted(
        grouped.items(), key=lambda item: max(row.date_received for row in item[1]), reverse=True,
    ):
        institution = institutions.get(institution_id)
        current_start = now.date() - timedelta(days=7)
        current = [row for row in complaints if row.date_received >= current_start]
        baseline = [row for row in complaints if cutoff <= row.date_received < current_start]
        baseline_weekly = len(baseline) / 11.0
        ratio = len(current) / max(baseline_weekly, 1.0)
        bucket = current_start.isoformat()
        identity = _hash(institution_id, product, bucket)
        event_key = f"complaint-spike:{identity}"
        material = institution is not None and len(current) >= 10 and ratio >= 2.0
        reason = (
            "unmatched_entity" if institution is None
            else "insufficient_recent_volume" if len(current) < 10
            else "below_spike_threshold"
        )
        state, suppression, is_public, existing = _decision(
            db, event_key, material=material, reason=reason, published=published, public_limit=public_limit,
        )
        if is_public and not existing:
            published += 1
        _record_count(counts, existing=existing, public=is_public, state=state)
        name = institution.display_name if institution else institution_id
        issues = sorted({_text(row.issue, 160) for row in current if _text(row.issue, 160)})[:5]
        publish_system_event(db, SystemEventDraft(
            event_key=event_key,
            event_type="consumer_complaint_spike",
            source_type="cfpb_complaint_database",
            source_record_id=identity,
            source_label="CFPB Consumer Complaint Database",
            source_url=CFPB_SOURCE,
            occurred_at=_utc(max((row.date_received for row in current), default=now.date())),
            publish_state=state,
            suppression_reason=suppression,
            backfill_status=backfill_status,
            importance=88 if ratio >= 4 else 80,
            issue_slug="economy",
            payload={
                "label": "Consumer complaint spike",
                "headline": f"Complaints about {name} rose for {product}",
                "summary": f"The CFPB database received {len(current)} {product.lower()} complaints associated with {name} in the last seven days, {ratio:.1f} times the recent weekly baseline. Complaints are consumer-submitted allegations and are not verified findings of wrongdoing.",
                "entity_type": "finance",
                "entity_id": institution_id,
                "accountability_path": f"/finance/{institution_id}",
                "current_count": len(current),
                "baseline_weekly": round(baseline_weekly, 1),
                "spike_ratio": round(ratio, 1),
                "product": product,
                "issues": issues,
                "source_label": "CFPB Consumer Complaint Database",
                "source_url": CFPB_SOURCE,
                "disclaimer": "Complaints are consumer-submitted allegations and are not verified findings of wrongdoing.",
            },
        ))
    return counts


def reconcile_court_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 1,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    now = _utc(as_of)
    cutoff = now.date() - timedelta(days=365)
    rows = (
        db.query(CourtEvent, CourtCase)
        .join(CourtCase, CourtCase.case_id == CourtEvent.case_id)
        .order_by(CourtEvent.event_date.desc(), CourtEvent.id.desc())
        .limit(candidate_limit)
        .all()
    )
    significant_types = {"order", "decision", "dismissal", "settlement", "appeal"}
    significant_assertions = {"finding", "decision", "dismissal", "settlement", "appeal"}
    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for row, case in rows:
        identity = _hash(case.case_id, row.id, row.event_date, row.event_type)
        event_key = f"court-event:{identity}"
        source_url = _https(row.document_url, _https(case.docket_url, COURT_SOURCE))
        material = (
            row.event_date >= cutoff
            and row.event_type in significant_types
            and row.assertion_kind in significant_assertions
            and bool(source_url)
        )
        reason = (
            "stale_source_record" if row.event_date < cutoff
            else "procedural_event_only" if row.event_type not in significant_types or row.assertion_kind not in significant_assertions
            else "missing_source_url" if not source_url
            else None
        )
        state, suppression, is_public, existing = _decision(
            db, event_key, material=material, reason=reason, published=published, public_limit=public_limit,
        )
        if is_public and not existing:
            published += 1
        _record_count(counts, existing=existing, public=is_public, state=state)
        event_label = row.event_type.replace("_", " ").title()
        summary = _text(row.summary) or "The source record did not include a short summary."
        publish_system_event(db, SystemEventDraft(
            event_key=event_key,
            event_type="major_court_event",
            source_type="official_court_record",
            source_record_id=identity,
            source_label=f"{case.court_name} court record",
            source_url=source_url,
            occurred_at=_utc(row.event_date),
            publish_state=state,
            suppression_reason=suppression,
            backfill_status=backfill_status,
            importance=92 if row.event_type == "decision" else 86,
            issue_slug="government-reform",
            payload={
                "label": f"Court {event_label.lower()}",
                "headline": f"{event_label} in {case.case_name}",
                "summary": summary,
                "case_id": case.case_id,
                "case_name": case.case_name,
                "court_name": case.court_name,
                "docket_number": case.docket_number,
                "procedural_status": case.procedural_status,
                "assertion_kind": row.assertion_kind,
                "source_label": f"{case.court_name} court record",
                "source_url": source_url,
                "disclaimer": "This card summarizes the cited court record and does not add findings beyond it.",
            },
        ))
    return counts


def reconcile_phase7_public_signal_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 1,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, dict[str, int]]:
    now = _utc(as_of)
    return {
        "insider_trades": reconcile_insider_trade_events(db, candidate_limit=candidate_limit, public_limit=public_limit, backfill_status=backfill_status, as_of=now),
        "health_safety": reconcile_health_safety_events(db, candidate_limit=candidate_limit, public_limit=public_limit, backfill_status=backfill_status, as_of=now),
        "consumer_complaints": reconcile_consumer_complaint_events(db, candidate_limit=max(candidate_limit, 1000), public_limit=public_limit, backfill_status=backfill_status, as_of=now),
        "court_events": reconcile_court_events(db, candidate_limit=candidate_limit, public_limit=public_limit, backfill_status=backfill_status, as_of=now),
    }

