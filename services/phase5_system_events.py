"""Durable Phase 5 public-record events.

Phase 5 starts with source-backed FDA and NHTSA recalls. The public feed is
intentionally sparse: every candidate remains auditable in ``system_events``,
while only the newest material records are published on each reconciliation.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from models.health_models import FDARecall, TrackedCompany
from models.social_models import SystemEvent
from models.transportation_models import NHTSARecall, TrackedTransportationCompany
from services.system_events import SystemEventDraft, publish_system_event


PHASE5_EVENT_TYPES = {"product_recall"}
FDA_RECALL_SOURCE = "https://www.accessdata.fda.gov/scripts/ires/index.cfm"
NHTSA_RECALL_SOURCE = "https://www.nhtsa.gov/recalls"


def _utc(value: datetime | date | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _parse_date(value: str | None) -> date | None:
    candidate = str(value or "").strip()
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def _text(value: Any, limit: int = 700) -> str | None:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}…"


def _fda_material(row: FDARecall) -> tuple[bool, str | None]:
    if row.recall_initiation_date is None:
        return False, "missing_occurrence_date"
    classification = (row.classification or "").strip().lower().replace("class ", "")
    if classification in {"iii", "3"}:
        return False, "below_materiality_threshold"
    return True, None


def _fda_draft(
    row: FDARecall,
    company: TrackedCompany,
    *,
    publish_state: str,
    suppression_reason: str | None,
    backfill_status: str,
) -> SystemEventDraft:
    classification = _text(row.classification, 80) or "FDA recall"
    product = _text(row.product_description, 220) or "a regulated health product"
    reason = _text(row.reason_for_recall) or "The FDA record did not include a short recall reason."
    status = _text(row.status, 80)
    recall_number = _text(row.recall_number, 120)
    occurred_at = _utc(row.recall_initiation_date or row.created_at)
    event_key = f"recall:fda:{row.dedupe_hash}"
    summary = (
        f"FDA records show {company.display_name} initiated a {classification} recall for {product}. "
        f"Reason: {reason}{f' Status: {status}.' if status else ''}"
    )
    return SystemEventDraft(
        event_key=event_key,
        event_type="product_recall",
        source_type="fda_recall",
        source_record_id=row.dedupe_hash,
        source_label="FDA recall database",
        source_url=FDA_RECALL_SOURCE,
        occurred_at=occurred_at,
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=92 if classification.lower() == "class i" else 78,
        issue_slug="health-care-reform",
        payload={
            "label": classification,
            "headline": f"{company.display_name} FDA recall: {product}",
            "summary": summary,
            "issue": {"slug": "health-care-reform", "title": "Health Care Reform"},
            "entity_type": "health",
            "entity_id": company.company_id,
            "recall_agency": "FDA",
            "recall_number": recall_number,
            "recall_classification": classification,
            "recall_status": status,
            "recall_product": product,
            "recall_reason": reason,
            "accountability_entity_name": company.display_name,
            "accountability_path": f"/health/{company.company_id}",
        },
    )


def _nhtsa_draft(
    row: NHTSARecall,
    company: TrackedTransportationCompany,
    *,
    publish_state: str,
    suppression_reason: str | None,
    backfill_status: str,
) -> SystemEventDraft:
    parsed_date = _parse_date(row.recall_date)
    vehicle = " ".join(
        str(value).strip()
        for value in (row.model_year, row.make, row.model)
        if value not in (None, "")
    ) or "vehicle"
    component = _text(row.component, 160)
    recall_summary = _text(row.summary) or "The NHTSA record did not include a short summary."
    consequence = _text(row.consequence)
    remedy = _text(row.remedy)
    occurred_at = _utc(parsed_date or row.created_at)
    source_url = (
        f"{NHTSA_RECALL_SOURCE}?nhtsaId={quote(row.recall_number)}"
        if row.recall_number else NHTSA_RECALL_SOURCE
    )
    event_key = f"recall:nhtsa:{row.dedupe_hash}"
    summary = (
        f"NHTSA records show {company.display_name} reported recall {row.recall_number} "
        f"for the {vehicle}{f' involving {component}' if component else ''}. {recall_summary}"
    )
    return SystemEventDraft(
        event_key=event_key,
        event_type="product_recall",
        source_type="nhtsa_recall",
        source_record_id=row.dedupe_hash,
        source_label="NHTSA recall database",
        source_url=source_url,
        occurred_at=occurred_at,
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=82 if consequence else 74,
        issue_slug="economy",
        payload={
            "label": "Vehicle recall",
            "headline": f"{company.display_name} recall affects {vehicle}",
            "summary": summary,
            "issue": {"slug": "economy", "title": "Economy"},
            "entity_type": "transportation",
            "entity_id": company.company_id,
            "recall_agency": "NHTSA",
            "recall_number": row.recall_number,
            "recall_component": component,
            "recall_product": vehicle,
            "recall_reason": recall_summary,
            "recall_consequence": consequence,
            "recall_remedy": remedy,
            "accountability_entity_name": company.display_name,
            "accountability_path": f"/transportation/{company.company_id}",
        },
    )


def reconcile_phase5_recall_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 3,
    backfill_status: str = "live",
) -> dict[str, int]:
    """Reconcile recent recalls without changing prior publish decisions."""

    existing = {
        key
        for (key,) in db.query(SystemEvent.event_key).filter(
            SystemEvent.event_type.in_(tuple(PHASE5_EVENT_TYPES))
        ).all()
    }
    candidates: list[tuple[datetime, str, Any, Any, bool, str | None]] = []

    fda_rows = (
        db.query(FDARecall, TrackedCompany)
        .join(TrackedCompany, TrackedCompany.company_id == FDARecall.company_id)
        .order_by(FDARecall.recall_initiation_date.desc(), FDARecall.id.desc())
        .limit(candidate_limit)
        .all()
    )
    for row, company in fda_rows:
        material, reason = _fda_material(row)
        candidates.append((_utc(row.recall_initiation_date or row.created_at), "fda", row, company, material, reason))

    nhtsa_rows = (
        db.query(NHTSARecall, TrackedTransportationCompany)
        .join(TrackedTransportationCompany, TrackedTransportationCompany.company_id == NHTSARecall.company_id)
        .order_by(NHTSARecall.recall_date.desc(), NHTSARecall.id.desc())
        .limit(candidate_limit)
        .all()
    )
    for row, company in nhtsa_rows:
        parsed_date = _parse_date(row.recall_date)
        material = parsed_date is not None
        candidates.append((
            _utc(parsed_date or row.created_at), "nhtsa", row, company, material,
            None if material else "missing_occurrence_date",
        ))

    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for _, source, row, company, material, material_reason in sorted(candidates, key=lambda item: item[0], reverse=True)[:candidate_limit]:
        counts["scanned"] += 1
        key = f"recall:{source}:{row.dedupe_hash}"
        if key in existing:
            counts["existing"] += 1
            continue
        if not material:
            state, reason = "suppressed", material_reason
        elif published < public_limit:
            state, reason = "published", None
            published += 1
            counts["published"] += 1
        else:
            state, reason = "suppressed", "batch_density_limit"
        if state == "suppressed":
            counts["suppressed"] += 1
        draft = (
            _fda_draft(row, company, publish_state=state, suppression_reason=reason, backfill_status=backfill_status)
            if source == "fda"
            else _nhtsa_draft(row, company, publish_state=state, suppression_reason=reason, backfill_status=backfill_status)
        )
        publish_system_event(db, draft)
        existing.add(key)
    return counts
