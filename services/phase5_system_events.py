"""Durable Phase 5 public-record events.

Phase 5 starts with source-backed FDA and NHTSA recalls. The public feed is
intentionally sparse: every candidate remains auditable in ``system_events``,
while only the newest material records are published on each reconciliation.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from models.agriculture_models import TrackedAgricultureCompany
from models.chemicals_models import TrackedChemicalCompany
from models.database import TrackedMember
from models.defense_models import TrackedDefenseCompany
from models.education_models import TrackedEducationCompany
from models.energy_models import TrackedEnergyCompany
from models.finance_models import TrackedInstitution
from models.health_models import FDARecall, TrackedCompany
from models.social_models import SystemEvent
from models.tech_models import TrackedTechCompany
from models.telecom_models import TrackedTelecomCompany
from models.transportation_models import NHTSARecall, TrackedTransportationCompany
from services.system_events import SystemEventDraft, publish_system_event


PHASE5_EVENT_TYPES = {"product_recall", "sanctions_match"}
FDA_RECALL_SOURCE = "https://www.accessdata.fda.gov/scripts/ires/index.cfm"
NHTSA_RECALL_SOURCE = "https://www.nhtsa.gov/recalls"
OFAC_SOURCE = "https://sanctionssearch.ofac.treas.gov/"

_SANCTIONED_STATUSES = {"sdn", "eu", "uk", "un", "multi", "sanctioned"}
_ISSUES = {
    "politics": {"slug": "government-reform", "title": "Government Reform"},
    "finance": {"slug": "economy", "title": "Economy"},
    "health": {"slug": "health-care-reform", "title": "Health Care Reform"},
    "technology": {"slug": "ai-safety", "title": "AI Safety"},
    "energy": {"slug": "climate-environment", "title": "Climate & Environment"},
    "defense": {"slug": "wars", "title": "Wars"},
    "chemicals": {"slug": "climate-environment", "title": "Climate & Environment"},
    "agriculture": {"slug": "economy", "title": "Economy"},
    "education": {"slug": "economy", "title": "Economy"},
    "telecom": {"slug": "economy", "title": "Economy"},
    "transportation": {"slug": "economy", "title": "Economy"},
}


@dataclass(frozen=True)
class _SanctionsSource:
    model: Any
    entity_type: str
    id_field: str
    path_prefix: str | None


_SANCTIONS_SOURCES = (
    _SanctionsSource(TrackedMember, "politics", "person_id", None),
    _SanctionsSource(TrackedInstitution, "finance", "institution_id", "/finance"),
    _SanctionsSource(TrackedCompany, "health", "company_id", "/health"),
    _SanctionsSource(TrackedTechCompany, "technology", "company_id", "/technology"),
    _SanctionsSource(TrackedDefenseCompany, "defense", "company_id", "/defense"),
    _SanctionsSource(TrackedEnergyCompany, "energy", "company_id", "/energy"),
    _SanctionsSource(TrackedTransportationCompany, "transportation", "company_id", "/transportation"),
    _SanctionsSource(TrackedChemicalCompany, "chemicals", "company_id", "/chemicals"),
    _SanctionsSource(TrackedAgricultureCompany, "agriculture", "company_id", "/agriculture"),
    _SanctionsSource(TrackedEducationCompany, "education", "company_id", "/education"),
    _SanctionsSource(TrackedTelecomCompany, "telecom", "company_id", "/telecom"),
)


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


def _json_object(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    try:
        parsed = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _sanctions_identity(entity_type: str, entity_id: str, details: dict[str, Any], status: str) -> str:
    canonical = json.dumps({"status": status, "details": details}, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return f"sanction:{entity_type}:{entity_id}:{digest}"


def _sanctions_source(details: dict[str, Any]) -> tuple[str, str, str, str | None, str | None]:
    opensanctions_id = _text(details.get("opensanctions_id"), 160)
    if opensanctions_id:
        source_url = f"https://www.opensanctions.org/entities/{quote(opensanctions_id)}/"
        programs = _text(details.get("sanctions") or details.get("datasets"))
        return "OpenSanctions record", source_url, "opensanctions", programs, opensanctions_id
    ent_num = _text(details.get("ent_num"), 80)
    source_url = f"{OFAC_SOURCE}Details.aspx?id={quote(ent_num)}" if ent_num else OFAC_SOURCE
    programs = _text(details.get("program"))
    return "U.S. Treasury OFAC record", source_url, "ofac_sdn", programs, ent_num


def _sanctions_draft(
    row: Any,
    source: _SanctionsSource,
    *,
    publish_state: str,
    suppression_reason: str | None,
    backfill_status: str,
) -> SystemEventDraft:
    entity_id = str(getattr(row, source.id_field))
    entity_name = _text(row.display_name, 220) or entity_id
    status = str(row.sanctions_status or "").strip().lower()
    details = _json_object(getattr(row, "sanctions_data", None))
    source_label, source_url, source_type, programs, source_id = _sanctions_source(details)
    record_name = _text(details.get("sdn_name") or details.get("caption") or details.get("name"), 220)
    checked_at = (
        getattr(row, "sanctions_checked_at", None)
        or getattr(row, "updated_at", None)
        or getattr(row, "created_at", None)
    )
    issue = _ISSUES.get(source.entity_type, _ISSUES["finance"])
    authority = "OpenSanctions" if source_type == "opensanctions" else "U.S. Treasury OFAC"
    status_label = "Multiple sanctions lists" if status == "multi" else status.upper()
    summary = (
        f"{source_label} identifies {record_name or entity_name} on {status_label} sanctions records"
        f"{f' connected to {programs}' if programs else ''}. This card reports the official-source match; "
        "it does not independently establish wrongdoing."
    )
    event_key = _sanctions_identity(source.entity_type, entity_id, details, status)
    return SystemEventDraft(
        event_key=event_key,
        event_type="sanctions_match",
        source_type=source_type,
        source_record_id=f"{source.entity_type}:{entity_id}:{source_id or event_key.rsplit(':', 1)[-1]}",
        source_label=source_label,
        source_url=source_url,
        occurred_at=_utc(checked_at),
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=96 if status in {"sdn", "multi"} else 88,
        issue_slug=issue["slug"],
        person_id=entity_id if source.entity_type == "politics" else None,
        payload={
            "label": status_label,
            "headline": f"{entity_name} appears on an official sanctions list",
            "summary": summary,
            "issue": issue,
            "entity_type": source.entity_type,
            "entity_id": entity_id,
            "sanction_authority": authority,
            "sanction_status": status_label,
            "sanction_programs": programs,
            "sanction_record_name": record_name,
            "sanction_checked_at": _utc(checked_at).isoformat(),
            "accountability_entity_name": entity_name,
            "accountability_path": f"{source.path_prefix}/{entity_id}" if source.path_prefix else None,
        },
    )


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
        row.event_key: row
        for row in db.query(SystemEvent).filter(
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
            existing[key].last_seen_at = datetime.now(timezone.utc)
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
        existing[key] = draft
    return counts


def reconcile_phase5_sanction_events(
    db: Session,
    *,
    candidate_limit: int = 250,
    public_limit: int = 2,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    """Publish only source-detailed sanctions matches, never raw name flags."""

    cutoff = _utc(as_of) - timedelta(days=90)
    existing = {
        key
        for (key,) in db.query(SystemEvent.event_key).filter(
            SystemEvent.event_type == "sanctions_match"
        ).all()
    }
    candidates: list[tuple[datetime, Any, _SanctionsSource, bool, str | None]] = []
    for source in _SANCTIONS_SOURCES:
        status_col = source.model.sanctions_status
        rows = (
            db.query(source.model)
            .filter(status_col.isnot(None), status_col != "", status_col != "clear")
            .order_by(source.model.sanctions_checked_at.desc(), source.model.id.desc())
            .limit(candidate_limit)
            .all()
        )
        for row in rows:
            status = str(row.sanctions_status or "").strip().lower()
            details = _json_object(getattr(row, "sanctions_data", None))
            checked_at = getattr(row, "sanctions_checked_at", None)
            if status not in _SANCTIONED_STATUSES:
                material, reason = False, "not_a_sanctions_designation"
            elif not details:
                material, reason = False, "missing_source_detail"
            elif checked_at is None:
                material, reason = False, "missing_check_date"
            elif _utc(checked_at) < cutoff:
                material, reason = False, "stale_source_check"
            else:
                material, reason = True, None
            occurred_at = _utc(
                getattr(row, "sanctions_checked_at", None)
                or getattr(row, "updated_at", None)
                or getattr(row, "created_at", None)
            )
            candidates.append((occurred_at, row, source, material, reason))

    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for _, row, source, material, material_reason in sorted(
        candidates, key=lambda item: item[0], reverse=True
    )[:candidate_limit]:
        counts["scanned"] += 1
        entity_id = str(getattr(row, source.id_field))
        details = _json_object(getattr(row, "sanctions_data", None))
        status = str(row.sanctions_status or "").strip().lower()
        key = _sanctions_identity(source.entity_type, entity_id, details, status)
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
        publish_system_event(
            db,
            _sanctions_draft(
                row,
                source,
                publish_state=state,
                suppression_reason=reason,
                backfill_status=backfill_status,
            ),
        )
        existing.add(key)
    return counts
