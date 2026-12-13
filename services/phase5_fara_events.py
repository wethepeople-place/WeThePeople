"""Source-backed, density-limited DOJ FARA disclosure events for Phase 5."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
import hashlib
from typing import Any

from sqlalchemy.orm import Session

from models.fara_models import FARAForeignPrincipal, FARARegistrant, FARAShortForm
from models.social_models import SystemEvent
from services.system_events import SystemEventDraft, publish_system_event


FARA_SOURCE = "https://efile.fara.gov/ords/f?p=171:130:0::NO:RP,130:P130_DATERANGE:N"


def _text(value: Any, limit: int = 260) -> str | None:
    cleaned = " ".join(str(value or "").split())
    if not cleaned:
        return None
    return cleaned if len(cleaned) <= limit else f"{cleaned[: limit - 1].rstrip()}."


def _date(value: Any) -> date | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def _event_key(registration_number: str, registration_date: date | None) -> str:
    identity = f"{registration_number}|{registration_date.isoformat() if registration_date else 'undated'}"
    return f"fara:{hashlib.sha256(identity.encode('utf-8')).hexdigest()}"


def _materiality(
    registrant: FARARegistrant | None,
    principals: list[FARAForeignPrincipal],
    registration_date: date | None,
    *,
    cutoff: date,
) -> tuple[bool, str | None]:
    if not principals or not str(principals[0].registration_number or "").strip():
        return False, "missing_source_detail"
    if registration_date is None:
        return False, "missing_occurrence_date"
    if registration_date < cutoff:
        return False, "stale_source_record"
    if registrant is not None and str(registrant.status or "").lower() == "terminated":
        return False, "terminated_registrant"
    active = [row for row in principals if str(row.status or "active").lower() != "terminated"]
    if not active:
        return False, "terminated_registration"
    if not _text((registrant.registrant_name if registrant else None) or principals[0].registrant_name):
        return False, "missing_source_detail"
    if not any(_text(row.foreign_principal_name) for row in active):
        return False, "missing_source_detail"
    return True, None


def _draft(
    registration_number: str,
    registration_date: date | None,
    registrant: FARARegistrant | None,
    principals: list[FARAForeignPrincipal],
    agent_count: int,
    *,
    publish_state: str,
    suppression_reason: str | None,
    backfill_status: str,
) -> SystemEventDraft:
    active = [row for row in principals if str(row.status or "active").lower() != "terminated"]
    rows = active or principals
    name = _text((registrant.registrant_name if registrant else None) or rows[0].registrant_name, 220) or registration_number
    items = [{
        "name": _text(row.foreign_principal_name, 220) or "Foreign principal",
        "country": _text(row.country, 120),
        "status": _text(row.status, 60) or "active",
        "registration_date": row.principal_registration_date,
    } for row in sorted(rows, key=lambda row: ((_text(row.country) or ""), (_text(row.foreign_principal_name) or "")))]
    countries = sorted({item["country"] for item in items if item["country"]})
    if len(items) == 1:
        headline = f"{name} registered to represent {items[0]['name']} under FARA"
    else:
        headline = f"{name} registered to represent {len(items)} foreign principals under FARA"
    country_text = ", ".join(countries[:4]) if countries else "country information unavailable"
    if len(countries) > 4:
        country_text += f" and {len(countries) - 4} more"
    summary = (
        f"U.S. Department of Justice FARA records list {name} under registration {registration_number} "
        f"for {len(items)} active foreign principal{'s' if len(items) != 1 else ''} ({country_text}). "
        "FARA registration is a disclosure requirement and does not by itself establish wrongdoing."
    )
    occurred_at = datetime.combine(
        registration_date or datetime.now(timezone.utc).date(),
        time.min,
        tzinfo=timezone.utc,
    )
    return SystemEventDraft(
        event_key=_event_key(registration_number, registration_date),
        event_type="fara_registration_batch",
        source_type="doj_fara",
        source_record_id=f"{registration_number}:{registration_date.isoformat() if registration_date else 'undated'}",
        source_label="DOJ FARA records",
        source_url=FARA_SOURCE,
        occurred_at=occurred_at,
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=min(92, 72 + min(len(items), 10) + min(len(countries), 5) * 2),
        issue_slug="government-reform",
        payload={
            "label": "FARA registration",
            "headline": headline,
            "summary": summary,
            "issue": {"slug": "government-reform", "title": "Government Reform"},
            "fara_registration_number": registration_number,
            "fara_registration_date": registration_date.isoformat() if registration_date else None,
            "fara_registrant_name": name,
            "fara_foreign_principal_count": len(items),
            "fara_foreign_principals": items,
            "fara_country_count": len(countries),
            "fara_agent_count": agent_count,
            "accountability_entity_name": name,
        },
    )


def reconcile_phase5_fara_events(
    db: Session,
    *,
    candidate_limit: int = 500,
    public_limit: int = 2,
    backfill_status: str = "live",
    as_of: datetime | None = None,
) -> dict[str, int]:
    """Group recent FARA foreign-principal registrations by registrant and day."""

    today = (as_of or datetime.now(timezone.utc)).date()
    cutoff = today - timedelta(days=365)
    rows = db.query(FARAForeignPrincipal).order_by(FARAForeignPrincipal.id.desc()).all()
    groups: dict[tuple[str, date | None], list[FARAForeignPrincipal]] = defaultdict(list)
    for row in rows:
        groups[(str(row.registration_number or "").strip(), _date(row.principal_registration_date))].append(row)

    ordered_groups = sorted(
        groups.items(),
        key=lambda item: (item[0][1] or date.min, len(item[1]), item[0][0]),
        reverse=True,
    )[:candidate_limit]
    registration_numbers = {key[0] for key, _ in ordered_groups if key[0]}
    registrants = {
        row.registration_number: row
        for row in db.query(FARARegistrant).filter(FARARegistrant.registration_number.in_(tuple(registration_numbers))).all()
    } if registration_numbers else {}
    agent_counts: dict[str, int] = defaultdict(int)
    if registration_numbers:
        for row in db.query(FARAShortForm).filter(FARAShortForm.registration_number.in_(tuple(registration_numbers))).all():
            if str(row.status or "active").lower() != "terminated":
                agent_counts[row.registration_number] += 1

    keys = [_event_key(registration_number, registration_date) for (registration_number, registration_date), _ in ordered_groups]
    existing = {
        row.event_key: row
        for row in db.query(SystemEvent).filter(SystemEvent.event_key.in_(tuple(keys))).all()
    } if keys else {}
    counts = {"published": 0, "suppressed": 0, "existing": 0, "scanned": 0}
    published = 0
    for ((registration_number, registration_date), principals), key in zip(ordered_groups, keys):
        counts["scanned"] += 1
        prior = existing.get(key)
        if prior is not None:
            state, reason = prior.publish_state, prior.suppression_reason
            counts["existing"] += 1
        else:
            material, reason = _materiality(registrants.get(registration_number), principals, registration_date, cutoff=cutoff)
            if not material:
                state = "suppressed"
            elif published < public_limit:
                state, reason = "published", None
                published += 1
                counts["published"] += 1
            else:
                state, reason = "suppressed", "batch_density_limit"
            if state == "suppressed":
                counts["suppressed"] += 1
        publish_system_event(db, _draft(
            registration_number,
            registration_date,
            registrants.get(registration_number),
            principals,
            agent_counts.get(registration_number, 0),
            publish_state=state,
            suppression_reason=reason,
            backfill_status=backfill_status,
        ))
    return counts

