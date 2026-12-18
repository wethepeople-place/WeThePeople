"""Durable system posts for the remaining Phase 5 accountability datasets."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
from typing import Any
from urllib.parse import quote

from sqlalchemy.orm import Session

from models.database import Anomaly, TrackedMember
from models.government_data_models import RegulatoryComment
from models.social_models import SystemEvent
from models.state_models import StateBill
from services.closed_loop_detection import find_closed_loops
from services.system_events import SystemEventDraft, publish_system_events


REGULATIONS_SOURCE = "https://www.regulations.gov/"
OPENSTATES_SOURCE = "https://openstates.org/"
ANOMALY_SOURCE = "https://wethepeople.place/research/anomalies"
CLOSED_LOOP_SOURCE = "https://wethepeople.place/influence/closed-loop"

_SECTOR_PATHS = {
    "finance": "/finance", "health": "/health", "technology": "/technology",
    "tech": "/technology", "energy": "/energy", "transportation": "/transportation",
    "defense": "/defense", "chemicals": "/chemicals", "agriculture": "/agriculture",
    "education": "/education", "telecom": "/telecom",
}


def _utc(value: datetime | date | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _hash(*parts: Any) -> str:
    canonical = "|".join(str(part or "").strip().lower() for part in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _text(value: Any, limit: int = 700) -> str | None:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}."


def _https(value: Any, fallback: str) -> str:
    candidate = str(value or "").strip()
    return candidate if candidate.startswith("https://") else fallback


def _issue(text: str | None) -> dict[str, str]:
    value = (text or "").lower()
    choices = (
        (("climate", "environment", "emission", "energy"), "climate-environment", "Climate & Environment"),
        (("health", "medical", "drug", "insurance"), "health-care-reform", "Health Care Reform"),
        (("police", "law enforcement", "criminal justice"), "police-conduct", "Police Conduct"),
        (("education", "school", "student"), "education-student-debt", "Education & Student Debt"),
        (("housing", "rent", "mortgage"), "housing-rent", "Housing & Rent"),
        (("war", "defense", "military", "foreign"), "wars", "Wars"),
        (("agriculture", "food", "farm"), "food-costs-security", "Food Costs & Food Security"),
        (("artificial intelligence", " ai ", "technology", "privacy", "telecom"), "ai-safety", "AI Safety"),
    )
    padded = f" {value} "
    for needles, slug, title in choices:
        if any(needle in padded for needle in needles):
            return {"slug": slug, "title": title}
    return {"slug": "economy", "title": "Economy"}


def _decision(
    db: Session,
    event_key: str,
    *,
    material: bool,
    reason: str | None,
    public_count: int,
    public_limit: int,
) -> tuple[str, str | None, bool, bool]:
    existing = db.query(SystemEvent.publish_state, SystemEvent.suppression_reason).filter_by(event_key=event_key).first()
    if existing:
        return existing[0], existing[1], existing[0] == "published", True
    if material and public_count < public_limit:
        return "published", None, True, False
    return "suppressed", reason or "density_limit", False, False


def _regulatory_comment_drafts(db: Session, limit: int, public_limit: int, backfill_status: str, as_of: datetime):
    rows = db.query(RegulatoryComment).order_by(RegulatoryComment.posted_date.desc(), RegulatoryComment.id.desc()).limit(limit).all()
    drafts: list[SystemEventDraft] = []
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    public_count = 0
    cutoff = as_of.date() - timedelta(days=730)
    for row in rows:
        counts["scanned"] += 1
        identity = row.comment_id or row.dedupe_hash
        event_key = f"reg-comment:{_hash(identity)}"
        source_url = f"https://www.regulations.gov/comment/{quote(str(row.comment_id), safe='')}" if row.comment_id else REGULATIONS_SOURCE
        material = bool(row.comment_id and row.title and row.commenter_name and row.posted_date and row.posted_date >= cutoff)
        reason = "missing_occurrence_date" if not row.posted_date else "stale_source_record" if row.posted_date < cutoff else "missing_source_detail"
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason=reason, public_count=public_count, public_limit=public_limit)
        if existing: counts["existing"] += 1
        elif is_public: public_count += 1; counts["published"] += 1
        else: counts["suppressed"] += 1
        title = _text(row.title, 240) or "Federal regulatory comment"
        commenter = _text(row.commenter_name, 180) or "Commenter not identified"
        issue = _issue(f"{title} {row.comment_text or ''}")
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="regulatory_comment", source_type="regulations_gov_comment",
            source_record_id=str(identity), source_label="Regulations.gov comment", source_url=source_url,
            occurred_at=_utc(row.posted_date), publish_state=state, suppression_reason=suppression,
            backfill_status=backfill_status, importance=78, issue_slug=issue["slug"],
            payload={
                "label": "Regulatory comment", "headline": f"{commenter} commented on {title}",
                "summary": f"Regulations.gov lists a comment from {commenter} on {title}. Filing a comment is participation in the public rulemaking process and does not by itself show improper influence.",
                "issue": issue, "accountability_entity_name": commenter,
                "influence_period": row.posted_date.isoformat() if row.posted_date else None,
                "influence_type": "Public rulemaking comment", "influence_agency": row.agency_id,
                "influence_record_count": 1, "influence_records": [{
                    "title": title, "description": _text(row.comment_text), "docket_id": row.docket_id,
                    "document_id": row.document_id, "agency": row.agency_id, "source_url": source_url,
                }],
                "influence_disclaimer": "A regulatory comment does not by itself show improper influence.",
            },
        ))
    return drafts, counts


def _state_bill_drafts(db: Session, limit: int, public_limit: int, backfill_status: str, as_of: datetime):
    rows = db.query(StateBill).order_by(StateBill.latest_action_date.desc(), StateBill.id.desc()).limit(limit).all()
    drafts: list[SystemEventDraft] = []
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    public_count = 0
    cutoff = as_of.date() - timedelta(days=550)
    for row in rows:
        counts["scanned"] += 1
        event_key = f"state-bill:{_hash(row.bill_id, row.latest_action_date, row.latest_action)}"
        source_url = _https(row.source_url, OPENSTATES_SOURCE)
        material = bool(row.latest_action_date and row.latest_action_date >= cutoff and row.identifier and row.title and row.source_url)
        reason = "missing_occurrence_date" if not row.latest_action_date else "stale_source_record" if row.latest_action_date < cutoff else "missing_source_detail"
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason=reason, public_count=public_count, public_limit=public_limit)
        if existing: counts["existing"] += 1
        elif is_public: public_count += 1; counts["published"] += 1
        else: counts["suppressed"] += 1
        title = _text(row.title, 260) or "State legislation update"
        issue = _issue(f"{title} {row.subjects or ''}")
        display = f"{row.state} {row.identifier}" if row.identifier else row.bill_id
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="state_bill_update", source_type="openstates_bill_action",
            source_record_id=f"{row.bill_id}:{row.latest_action_date or 'unknown'}", source_label="OpenStates bill record",
            source_url=source_url, occurred_at=_utc(row.latest_action_date), publish_state=state,
            suppression_reason=suppression, backfill_status=backfill_status, importance=76, issue_slug=issue["slug"],
            payload={
                "label": "State bill update", "headline": f"{display}: {title}",
                "summary": f"OpenStates reports the latest action on {display}: {row.latest_action or 'Action details unavailable'}.",
                "issue": issue, "accountability_entity_name": f"{row.state} legislature",
                "influence_period": row.latest_action_date.isoformat() if row.latest_action_date else None,
                "influence_type": row.latest_action or "State legislative action",
                "influence_record_count": 1, "influence_records": [{
                    "title": title, "description": _text(row.latest_action), "bill_id": row.bill_id,
                    "identifier": row.identifier, "sponsor": row.sponsor_name, "source_url": source_url,
                }],
                "influence_disclaimer": "This card reports a state legislative action from the cited bill record.",
            },
        ))
    return drafts, counts


def _anomaly_drafts(db: Session, limit: int, public_limit: int, backfill_status: str, as_of: datetime):
    rows = db.query(Anomaly).order_by(Anomaly.score.desc(), Anomaly.detected_at.desc(), Anomaly.id.desc()).limit(limit).all()
    members = {row.person_id: row for row in db.query(TrackedMember).all()}
    drafts: list[SystemEventDraft] = []
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    public_count = 0
    cutoff = as_of - timedelta(days=730)
    for row in rows:
        counts["scanned"] += 1
        event_key = f"anomaly:{_hash(row.dedupe_hash)}"
        detected = _utc(row.detected_at)
        material = bool(row.score >= 7 and detected >= cutoff and row.title and row.description)
        reason = "stale_source_record" if detected < cutoff else "below_materiality_threshold" if row.score < 7 else "missing_source_detail"
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason=reason, public_count=public_count, public_limit=public_limit)
        if existing: counts["existing"] += 1
        elif is_public: public_count += 1; counts["published"] += 1
        else: counts["suppressed"] += 1
        evidence = []
        try:
            parsed = json.loads(row.evidence or "[]")
            evidence = parsed if isinstance(parsed, list) else [parsed]
        except (TypeError, ValueError):
            evidence = []
        person_id = row.entity_id if row.entity_type == "person" and row.entity_id in members else None
        entity_name = _text(row.entity_name, 180) or (members[person_id].display_name if person_id else row.entity_id)
        issue = _issue(f"{row.title} {row.description}")
        evidence_source = next(
            (
                item.get("source_url")
                for item in evidence
                if isinstance(item, dict) and str(item.get("source_url") or "").startswith("https://")
            ),
            ANOMALY_SOURCE,
        )
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="anomaly_detected", source_type="internal_anomaly_detector",
            source_record_id=row.dedupe_hash, source_label="Source-backed timing review", source_url=evidence_source,
            occurred_at=detected, publish_state=state, suppression_reason=suppression,
            backfill_status=backfill_status, importance=min(99, 65 + round(row.score * 3)), issue_slug=issue["slug"], person_id=person_id,
            payload={
                "label": "Data pattern", "headline": row.title,
                "summary": f"{row.description} This automated pattern is a lead for review, not proof of wrongdoing.",
                "issue": issue, "accountability_entity_name": entity_name,
                "accountability_path": f"/politics/people/{person_id}" if person_id else "/research/anomalies",
                "influence_period": detected.date().isoformat(), "influence_amount": row.score,
                "influence_type": row.pattern_type, "influence_record_count": len(evidence),
                "influence_records": evidence[:25],
                "influence_disclaimer": "Automated anomaly detection identifies patterns for review; it is not proof of wrongdoing.",
            },
        ))
    return drafts, counts


def _closed_loop_drafts(db: Session, limit: int, public_limit: int, backfill_status: str, as_of: datetime):
    result = find_closed_loops(
        db, min_donation=1_000, year_from=max(2020, as_of.year - 6), year_to=as_of.year,
        limit=limit, offset=0, max_per_company=1,
    )
    loops = result.get("closed_loops", [])
    drafts: list[SystemEventDraft] = []
    counts = {"scanned": 0, "published": 0, "suppressed": 0, "existing": 0}
    public_count = 0
    for loop in loops:
        counts["scanned"] += 1
        company = loop.get("company") or {}; politician = loop.get("politician") or {}
        bill = loop.get("bill") or {}; donation = loop.get("donation") or {}; lobbying = loop.get("lobbying") or {}
        identity = _hash(company.get("entity_type"), company.get("entity_id"), politician.get("person_id"), bill.get("bill_id"))
        event_key = f"closed-loop:{identity}"
        amount = float(donation.get("total_amount") or 0)
        material = bool(company.get("entity_id") and politician.get("person_id") and bill.get("bill_id") and amount >= 1_000)
        state, suppression, is_public, existing = _decision(db, event_key, material=material, reason="missing_source_detail", public_count=public_count, public_limit=public_limit)
        if existing: counts["existing"] += 1
        elif is_public: public_count += 1; counts["published"] += 1
        else: counts["suppressed"] += 1
        company_name = _text(company.get("display_name"), 180) or str(company.get("entity_id") or "Organization")
        person_name = _text(politician.get("display_name"), 180) or str(politician.get("person_id") or "Representative")
        bill_title = _text(bill.get("title"), 240) or str(bill.get("bill_id") or "related legislation")
        issue = _issue(f"{bill.get('policy_area') or ''} {bill_title}")
        sector_path = _SECTOR_PATHS.get(str(company.get("entity_type") or "").lower())
        drafts.append(SystemEventDraft(
            event_key=event_key, event_type="closed_influence_loop", source_type="closed_loop_analysis",
            source_record_id=identity, source_label="WeThePeople source-linked analysis", source_url=CLOSED_LOOP_SOURCE,
            occurred_at=as_of, publish_state=state, suppression_reason=suppression,
            backfill_status=backfill_status, importance=96, issue_slug=issue["slug"], person_id=politician.get("person_id"),
            payload={
                "label": "Influence loop", "headline": f"{company_name}, {person_name}, and {bill.get('bill_id') or 'legislation'} form a documented influence chain",
                "summary": f"The linked records show {company_name} lobbying on related issues, {_money(amount)} in reported donations connected to {person_name}, and {bill_title} in the representative's committee path. This correlation is not proof of a quid pro quo or wrongdoing.",
                "issue": issue, "accountability_entity_name": company_name,
                "accountability_path": f"{sector_path}/{company.get('entity_id')}" if sector_path else "/influence/closed-loop",
                "influence_amount": amount, "influence_period": donation.get("latest_date"),
                "influence_type": "Donation + lobbying + committee legislation", "influence_record_count": 3,
                "influence_records": [
                    {"title": "Reported donations", "amount": amount, **donation},
                    {"title": "Lobbying filings", "amount": lobbying.get("total_income"), **lobbying},
                    {"title": bill_title, "bill_id": bill.get("bill_id"), "description": bill.get("latest_action") or bill.get("status_bucket")},
                ],
                "influence_disclaimer": "A documented correlation is not proof of a quid pro quo or wrongdoing.",
            },
        ))
    return drafts, counts


def _money(value: float) -> str:
    return f"${value:,.0f}"


def reconcile_phase5_remaining_events(
    db: Session,
    *,
    candidate_limit: int = 250,
    public_limit: int = 1,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, dict[str, int]]:
    as_of = _utc(as_of)
    builders = {
        "regulatory_comments": _regulatory_comment_drafts,
        "state_bills": _state_bill_drafts,
        "anomalies": _anomaly_drafts,
        "closed_loops": _closed_loop_drafts,
    }
    results: dict[str, dict[str, int]] = {}
    for name, builder in builders.items():
        drafts, counts = builder(db, candidate_limit, public_limit, backfill_status, as_of)
        publish_system_events(db, drafts)
        results[name] = counts
    return results

