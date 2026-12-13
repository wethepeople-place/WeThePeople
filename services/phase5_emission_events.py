"""Material, company-level EPA GHGRP system events for Phase 5."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
import hashlib
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from models.energy_models import EnergyEmission, TrackedEnergyCompany
from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event


EPA_GHGRP_SOURCE = "https://ghgdata.epa.gov/ghgp/main.do"


def _utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _event_key(company_id: str, reporting_year: int) -> str:
    identity = f"{company_id}|{reporting_year}"
    return f"emissions:{hashlib.sha256(identity.encode('utf-8')).hexdigest()}"


def _materiality(total: float, previous_total: float | None) -> tuple[bool, str | None, float | None, float | None]:
    if total < 100_000:
        return False, "below_materiality_threshold", None, None
    if previous_total is None or previous_total <= 0:
        return False, "missing_comparison_year", None, None
    change = total - previous_total
    change_pct = change / previous_total
    if abs(change) < 100_000 and abs(change_pct) < 0.10:
        return False, "immaterial_year_over_year_change", change, change_pct
    return True, None, change, change_pct


def _draft(
    company: TrackedEnergyCompany,
    rows: list[EnergyEmission],
    previous_rows: list[EnergyEmission],
    *,
    publish_state: str,
    suppression_reason: str | None,
    backfill_status: str,
) -> SystemEventDraft:
    year = int(rows[0].reporting_year)
    total = sum(float(row.total_emissions or 0) for row in rows)
    previous_total = sum(float(row.total_emissions or 0) for row in previous_rows) if previous_rows else None
    change = total - previous_total if previous_total is not None else None
    change_pct = change / previous_total if previous_total and change is not None else None
    direction = "increased" if change is not None and change > 0 else "decreased" if change is not None and change < 0 else "held steady"
    ordered = sorted(rows, key=lambda row: float(row.total_emissions or 0), reverse=True)
    facilities = [{
        "facility_id": row.facility_id_epa,
        "facility_name": row.facility_name or f"EPA facility {row.facility_id_epa}",
        "state": row.facility_state,
        "total_co2e": round(float(row.total_emissions or 0), 3),
        "source_url": row.source_url or EPA_GHGRP_SOURCE,
    } for row in ordered]
    name = company.display_name
    headline = f"{name} reported {total:,.0f} metric tons of greenhouse gas emissions for {year}"
    if change_pct is not None:
        headline = f"{name}'s reported greenhouse gas emissions {direction} {abs(change_pct) * 100:.1f}% in {year}"
    summary = (
        f"EPA Greenhouse Gas Reporting Program records associate {len(facilities)} reporting "
        f"facilit{'y' if len(facilities) == 1 else 'ies'} with {name} for {year}, totaling {total:,.0f} metric tons CO2e. "
        "Facility totals are not ownership-adjusted and do not by themselves establish a violation."
    )
    source_url = facilities[0]["source_url"] if facilities else EPA_GHGRP_SOURCE
    occurred_at = max((_utc(row.created_at) for row in rows), default=datetime.now(timezone.utc))
    return SystemEventDraft(
        event_key=_event_key(company.company_id, year),
        event_type="emissions_report",
        source_type="epa_ghgrp",
        source_record_id=f"{company.company_id}:{year}",
        source_label="EPA GHGRP record",
        source_url=source_url,
        occurred_at=occurred_at,
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=min(92, 70 + int(total >= 1_000_000) * 8 + int(abs(change or 0) >= 1_000_000) * 8),
        issue_slug="climate-environment",
        payload={
            "label": "EPA emissions report",
            "headline": headline,
            "summary": summary,
            "issue": {"slug": "climate-environment", "title": "Climate & Environment"},
            "entity_type": "energy",
            "entity_id": company.company_id,
            "emission_reporting_year": year,
            "emission_total_co2e": round(total, 3),
            "emission_previous_year": year - 1 if previous_total is not None else None,
            "emission_previous_total_co2e": round(previous_total, 3) if previous_total is not None else None,
            "emission_yoy_change": round(change, 3) if change is not None else None,
            "emission_yoy_change_pct": round(change_pct, 6) if change_pct is not None else None,
            "emission_direction": direction,
            "emission_facility_count": len(facilities),
            "emission_facilities": facilities,
            "accountability_entity_name": name,
            "accountability_path": f"/energy/{company.company_id}",
        },
    )


def reconcile_phase5_emission_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 2,
    backfill_status: str = "live",
) -> dict[str, int]:
    """Publish only the latest material company/year changes, grouped by facility."""

    global_latest = db.query(func.max(EnergyEmission.reporting_year)).scalar()
    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    if global_latest is None:
        return counts

    records = (
        db.query(EnergyEmission, TrackedEnergyCompany)
        .join(TrackedEnergyCompany, TrackedEnergyCompany.company_id == EnergyEmission.company_id)
        .filter(EnergyEmission.reporting_year.in_((int(global_latest), int(global_latest) - 1)))
        .order_by(EnergyEmission.created_at.desc(), EnergyEmission.id.desc())
        .limit(candidate_limit * 25)
        .all()
    )
    groups: dict[tuple[str, int], dict[str, Any]] = defaultdict(lambda: {"rows": []})
    companies: dict[str, TrackedEnergyCompany] = {}
    for row, company in records:
        groups[(row.company_id, int(row.reporting_year))]["rows"].append(row)
        companies[row.company_id] = company

    latest_company_ids = list({company_id for company_id, year in groups if year == int(global_latest)})
    def priority(company_id: str) -> tuple[float, float, float, str]:
        current_total = sum(float(row.total_emissions or 0) for row in groups[(company_id, int(global_latest))]["rows"])
        previous = groups.get((company_id, int(global_latest) - 1), {}).get("rows", [])
        previous_total = sum(float(row.total_emissions or 0) for row in previous)
        change = current_total - previous_total if previous_total else 0.0
        change_pct = abs(change / previous_total) if previous_total else 0.0
        return (-change_pct, -abs(change), -current_total, company_id)

    latest_company_ids = sorted(latest_company_ids, key=priority)[:candidate_limit]
    keys = [_event_key(company_id, int(global_latest)) for company_id in latest_company_ids]
    existing = {
        row.event_key: row
        for row in db.query(SystemEvent).filter(SystemEvent.event_key.in_(tuple(keys))).all()
    } if keys else {}

    published = 0
    for company_id, key in zip(latest_company_ids, keys):
        counts["scanned"] += 1
        current = groups[(company_id, int(global_latest))]["rows"]
        previous = groups.get((company_id, int(global_latest) - 1), {}).get("rows", [])
        prior = existing.get(key)
        total = sum(float(row.total_emissions or 0) for row in current)
        previous_total = sum(float(row.total_emissions or 0) for row in previous) if previous else None
        if prior is not None:
            state, reason = prior.publish_state, prior.suppression_reason
            counts["existing"] += 1
        else:
            material, material_reason, _, _ = _materiality(total, previous_total)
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
        publish_system_event(db, _draft(
            companies[company_id], current, previous,
            publish_state=state,
            suppression_reason=reason,
            backfill_status=backfill_status,
        ))
    return counts
