"""Source-backed, density-limited SEC filing events for Phase 5."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import hashlib
from typing import Any

from sqlalchemy.orm import Session

from models.agriculture_models import SECAgricultureFiling, TrackedAgricultureCompany
from models.chemicals_models import SECChemicalFiling, TrackedChemicalCompany
from models.defense_models import SECDefenseFiling, TrackedDefenseCompany
from models.education_models import SECEducationFiling, TrackedEducationCompany
from models.energy_models import SECEnergyFiling, TrackedEnergyCompany
from models.finance_models import SECFiling, TrackedInstitution
from models.health_models import SECHealthFiling, TrackedCompany
from models.social_models import SystemEvent
from models.tech_models import SECTechFiling, TrackedTechCompany
from models.telecom_models import SECTelecomFiling, TrackedTelecomCompany
from models.transportation_models import SECTransportationFiling, TrackedTransportationCompany
from services.system_events import SystemEventDraft, publish_system_event


SEC_SEARCH_SOURCE = "https://www.sec.gov/edgar/search/"
_MATERIAL_FORMS = {
    "8-K", "10-K", "10-Q", "20-F", "6-K", "DEF14A", "S-1", "S-4", "SC13D", "SC13G",
}
_FORM_IMPORTANCE = {
    "10-K": 88,
    "20-F": 88,
    "S-1": 86,
    "S-4": 86,
    "8-K": 84,
    "10-Q": 80,
    "SC13D": 78,
    "SC13G": 76,
    "6-K": 74,
    "DEF14A": 72,
}
_ISSUES = {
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
class _SECFilingSource:
    filing_model: Any
    entity_model: Any
    entity_type: str
    entity_id_field: str
    filing_entity_field: str
    path_prefix: str


_SEC_SOURCES = (
    _SECFilingSource(SECFiling, TrackedInstitution, "finance", "institution_id", "institution_id", "/finance"),
    _SECFilingSource(SECHealthFiling, TrackedCompany, "health", "company_id", "company_id", "/health"),
    _SECFilingSource(SECTechFiling, TrackedTechCompany, "technology", "company_id", "company_id", "/technology"),
    _SECFilingSource(SECDefenseFiling, TrackedDefenseCompany, "defense", "company_id", "company_id", "/defense"),
    _SECFilingSource(SECEnergyFiling, TrackedEnergyCompany, "energy", "company_id", "company_id", "/energy"),
    _SECFilingSource(SECTransportationFiling, TrackedTransportationCompany, "transportation", "company_id", "company_id", "/transportation"),
    _SECFilingSource(SECChemicalFiling, TrackedChemicalCompany, "chemicals", "company_id", "company_id", "/chemicals"),
    _SECFilingSource(SECAgricultureFiling, TrackedAgricultureCompany, "agriculture", "company_id", "company_id", "/agriculture"),
    _SECFilingSource(SECEducationFiling, TrackedEducationCompany, "education", "company_id", "company_id", "/education"),
    _SECFilingSource(SECTelecomFiling, TrackedTelecomCompany, "telecom", "company_id", "company_id", "/telecom"),
)


def _utc(value: datetime | date | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _text(value: Any, limit: int = 360) -> str | None:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}."


def _normalized_form(value: Any) -> tuple[str, bool]:
    raw = str(value or "").strip().upper()
    amendment = raw.endswith("/A")
    base = raw[:-2] if amendment else raw
    return base.replace(" ", ""), amendment


def _event_key(entity_type: str, entity_id: str, filing_date: date | None) -> str:
    identity = f"{entity_type}|{entity_id}|{filing_date.isoformat() if filing_date else 'undated'}"
    return f"sec-filings:{hashlib.sha256(identity.encode('utf-8')).hexdigest()}"


def _group_materiality(
    filings: list[Any],
    filing_date: date | None,
    *,
    cutoff: date,
) -> tuple[bool, str | None]:
    if filing_date is None:
        return False, "missing_occurrence_date"
    if filing_date < cutoff:
        return False, "stale_source_record"
    forms = [_normalized_form(row.form_type) for row in filings]
    if forms and all(amendment for _, amendment in forms):
        return False, "amendment_only"
    if not any(form in _MATERIAL_FORMS and not amendment for form, amendment in forms):
        return False, "below_materiality_threshold"
    return True, None


def _sec_draft(
    source: _SECFilingSource,
    entity: Any,
    filings: list[Any],
    filing_date: date | None,
    *,
    publish_state: str,
    suppression_reason: str | None,
    backfill_status: str,
) -> SystemEventDraft:
    entity_id = str(getattr(entity, source.entity_id_field))
    entity_name = _text(entity.display_name, 220) or entity_id
    ordered = sorted(filings, key=lambda row: (str(row.form_type), str(row.accession_number)))
    items = [{
        "accession_number": str(row.accession_number),
        "form_type": str(row.form_type),
        "description": _text(row.description),
        "filing_url": row.filing_url or row.primary_doc_url or SEC_SEARCH_SOURCE,
    } for row in ordered]
    display_forms = list(dict.fromkeys(str(row.form_type).strip().upper() for row in ordered))
    material_forms = [_normalized_form(row.form_type)[0] for row in ordered]
    importance = max((_FORM_IMPORTANCE.get(form, 64) for form in material_forms), default=64)
    date_label = (
        f"{filing_date.strftime('%b')} {filing_date.day}, {filing_date.year}"
        if filing_date else "an unavailable date"
    )
    forms_label = ", ".join(display_forms[:3])
    if len(display_forms) > 3:
        forms_label += f" and {len(display_forms) - 3} more"
    count = len(items)
    issue = _ISSUES[source.entity_type]
    source_url = next((item["filing_url"] for item in items if item["filing_url"]), SEC_SEARCH_SOURCE)
    summary = (
        f"SEC EDGAR records show {entity_name} filed {forms_label or 'public disclosures'} on {date_label}. "
        "These are public company disclosures and do not by themselves establish wrongdoing."
    )
    return SystemEventDraft(
        event_key=_event_key(source.entity_type, entity_id, filing_date),
        event_type="sec_filing_batch",
        source_type="sec_edgar",
        source_record_id=f"{source.entity_type}:{entity_id}:{filing_date.isoformat() if filing_date else 'undated'}",
        source_label="SEC EDGAR filings",
        source_url=source_url if str(source_url).startswith("https://") else SEC_SEARCH_SOURCE,
        occurred_at=_utc(filing_date or max((row.created_at for row in filings), default=None)),
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=importance,
        issue_slug=issue["slug"],
        payload={
            "label": "SEC filing" if count == 1 else f"{count} SEC filings",
            "headline": f"{entity_name} filed {forms_label or 'new disclosures'} with the SEC",
            "summary": summary,
            "issue": issue,
            "entity_type": source.entity_type,
            "entity_id": entity_id,
            "sec_filing_date": filing_date.isoformat() if filing_date else None,
            "sec_filing_count": count,
            "sec_form_types": display_forms,
            "sec_filings": items,
            "accountability_entity_name": entity_name,
            "accountability_path": f"{source.path_prefix}/{entity_id}",
        },
    )


def reconcile_phase5_sec_filing_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 2,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    """Group filings by issuer/day and publish only recent material disclosures."""

    cutoff = (_utc(as_of) - timedelta(days=180)).date()
    groups: dict[tuple[str, str, date | None], dict[str, Any]] = defaultdict(lambda: {"filings": []})
    for source in _SEC_SOURCES:
        filing_entity = getattr(source.filing_model, source.filing_entity_field)
        entity_identity = getattr(source.entity_model, source.entity_id_field)
        rows = (
            db.query(source.filing_model, source.entity_model)
            .join(source.entity_model, entity_identity == filing_entity)
            .order_by(source.filing_model.filing_date.desc(), source.filing_model.id.desc())
            .limit(candidate_limit)
            .all()
        )
        for filing, entity in rows:
            entity_id = str(getattr(entity, source.entity_id_field))
            group = groups[(source.entity_type, entity_id, filing.filing_date)]
            group.update({"source": source, "entity": entity, "filing_date": filing.filing_date})
            group["filings"].append(filing)

    ordered_groups = sorted(
        groups.values(),
        key=lambda group: group["filing_date"] or date.min,
        reverse=True,
    )[:candidate_limit]
    keys = [
        _event_key(group["source"].entity_type, str(getattr(group["entity"], group["source"].entity_id_field)), group["filing_date"])
        for group in ordered_groups
    ]
    existing = {
        row.event_key: row
        for row in db.query(SystemEvent).filter(
            SystemEvent.event_type == "sec_filing_batch",
            SystemEvent.event_key.in_(tuple(keys)),
        ).all()
    } if keys else {}

    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for group, key in zip(ordered_groups, keys):
        counts["scanned"] += 1
        prior = existing.get(key)
        if prior is not None:
            state, reason = prior.publish_state, prior.suppression_reason
            counts["existing"] += 1
        else:
            material, material_reason = _group_materiality(
                group["filings"], group["filing_date"], cutoff=cutoff,
            )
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
            _sec_draft(
                group["source"], group["entity"], group["filings"], group["filing_date"],
                publish_state=state,
                suppression_reason=reason,
                backfill_status=backfill_status,
            ),
        )
    return counts
