"""Durable feed events for forecasts and representative promises.

The public feed is deliberately sparse: forecast events are emitted only for
public lifecycle changes or material external movement, while newly imported
promises are grouped by representative and publication day.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timezone
import hashlib
import json
from typing import Any, Iterable
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from models.civic_models import Milestone, Promise, PromiseEvidenceReview
from models.database import TrackedMember
from models.forecast_models import ExternalForecastMarket, ForecastMarket
from models.issue_models import Issue
from models.social_models import SystemEvent
from services.promise_verdict import assess_promise_actions
from services.system_events import SystemEventDraft, publish_system_event


MATERIAL_MOVEMENT = 0.10
PHASE4_EVENT_TYPES = {
    "forecast_opened",
    "forecast_resolved",
    "forecast_movement",
    "promise_created",
    "promise_evidence_added",
    "promise_status_changed",
}

# Promise imports use a broader research taxonomy than the public Agenda. Keep
# that internal taxonomy, but translate it before publishing a feed card.
PROMISE_CATEGORY_ISSUE_ALIASES = {
    "budget": "federal-budget-debt",
    "criminal-justice": "crime-violence",
    "economic-justice": "economy",
    "education": "education-student-debt",
    "energy": "climate-environment",
    "environment": "climate-environment",
    "ethics": "government-corruption",
    "government-reform": "government-corruption",
    "guns": "crime-violence",
    "healthcare": "health-care-reform",
    "housing": "housing-rent",
    "labor": "jobs-unemployment",
    "public-safety": "crime-violence",
    "social-welfare": "welfare-entitlements",
    "tax-policy": "taxes",
}

POLICE_CONDUCT_TERMS = (
    "body camera",
    "bodycam",
    "law enforcement accountability",
    "no-knock",
    "no knock warrant",
    "police accountability",
    "police brutality",
    "police conduct",
    "police misconduct",
    "police reform",
    "qualified immunity",
    "use of force",
)


def _utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _digest(*parts: Any, length: int = 24) -> str:
    canonical = "|".join(str(part or "").strip() for part in parts)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:length]


def _source_label(url: str, fallback: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    return host or fallback


def _https_source(url: str | None, fallback: str) -> str:
    candidate = str(url or "").strip()
    return candidate if candidate.startswith("https://") else fallback


def _issue(db: Session, slug: str | None) -> dict[str, str]:
    normalized = (slug or "").strip().lower().replace("_", "-")
    if normalized:
        row = db.query(Issue).filter(Issue.slug == normalized).first()
        if row is not None:
            return {"slug": row.slug, "title": row.title}
    return {"slug": "legislation", "title": "Legislation"}

def _promise_issue(db: Session, promise: Promise, *context: str | None) -> dict[str, str]:
    """Resolve an imported promise taxonomy value to a public Agenda topic."""

    category = (promise.category or "").strip().lower().replace("_", "-")
    searchable = " ".join(
        str(value or "").strip().lower()
        for value in (promise.title, promise.description, category, *context)
    )

    # Police accountability is narrower than the general criminal-justice
    # category, so its content signal must win before category aliases.
    if any(term in searchable for term in POLICE_CONDUCT_TERMS):
        police = _issue(db, "police-conduct")
        if police["slug"] != "legislation":
            return police

    direct = _issue(db, category)
    if direct["slug"] != "legislation":
        return direct

    alias = PROMISE_CATEGORY_ISSUE_ALIASES.get(category)
    if alias:
        resolved = _issue(db, alias)
        if resolved["slug"] != "legislation":
            return resolved
    return direct


def _promise_group_issue(db: Session, promises: Iterable[Promise]) -> dict[str, str]:
    """Choose the majority Agenda topic for a grouped representative post."""

    resolved = [_promise_issue(db, promise) for promise in promises]
    usable = [issue for issue in resolved if issue["slug"] != "legislation"]
    if not usable:
        return {"slug": "legislation", "title": "Legislation"}
    counts = Counter(issue["slug"] for issue in usable)
    winner = max(counts, key=lambda slug: (counts[slug], -next(
        index for index, issue in enumerate(usable) if issue["slug"] == slug
    )))
    return next(issue for issue in usable if issue["slug"] == winner)


def _promise_action_record(db: Session, promise: Promise) -> dict[str, Any]:
    """Return the current reviewed legislative-action assessment."""

    reviews = db.query(PromiseEvidenceReview).filter(
        PromiseEvidenceReview.promise_id == promise.id,
    ).all()
    return assess_promise_actions(reviews)


def audit_promise_event_topics(db: Session) -> dict[str, int]:
    """Audit and repair the topic stored on every durable promise feed event."""

    rows = (
        db.query(SystemEvent)
        .filter(SystemEvent.event_type.in_((
            "promise_created", "promise_evidence_added", "promise_status_changed",
        )))
        .all()
    )
    stats = {"topic_scanned": len(rows), "topic_updated": 0, "topic_unresolved": 0}
    for row in rows:
        try:
            payload = json.loads(row.payload_json or "{}")
        except (TypeError, ValueError):
            stats["topic_unresolved"] += 1
            continue

        promises: list[Promise] = []
        if row.event_type == "promise_created":
            promise_ids = [
                item.get("id") for item in payload.get("promise_items", [])
                if isinstance(item, dict) and item.get("id") is not None
            ]
            if promise_ids:
                found = {
                    promise.id: promise
                    for promise in db.query(Promise).filter(Promise.id.in_(tuple(promise_ids))).all()
                }
                promises = [found[promise_id] for promise_id in promise_ids if promise_id in found]
            issue = _promise_group_issue(db, promises) if promises else None
        else:
            promise_id = payload.get("promise_id")
            promise = db.query(Promise).filter(Promise.id == promise_id).first() if promise_id is not None else None
            if promise is not None:
                promises = [promise]
                issue = _promise_issue(
                    db,
                    promise,
                    payload.get("headline"),
                    payload.get("summary"),
                    payload.get("promise_evidence_title"),
                )
            else:
                issue = None

        if not promises or issue is None or issue["slug"] == "legislation":
            stats["topic_unresolved"] += 1
            continue
        if row.issue_slug == issue["slug"] and payload.get("issue") == issue:
            continue
        row.issue_slug = issue["slug"]
        payload["issue"] = issue
        row.payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        stats["topic_updated"] += 1

    db.flush()
    return stats


def audit_promise_event_verdicts(db: Session) -> dict[str, int]:
    """Refresh lifecycle and action verdicts inside existing promise events.

    System events keep their stable IDs and engagement. Only the promise
    snapshot inside each payload is updated to the latest reviewed state.
    """

    rows = (
        db.query(SystemEvent)
        .filter(SystemEvent.event_type.in_((
            "promise_created", "promise_evidence_added", "promise_status_changed",
        )))
        .all()
    )
    stats = {"verdict_scanned": len(rows), "verdict_updated": 0, "verdict_unresolved": 0}
    for row in rows:
        try:
            payload = json.loads(row.payload_json or "{}")
        except (TypeError, ValueError):
            stats["verdict_unresolved"] += 1
            continue

        changed = False
        if row.event_type == "promise_created":
            items = payload.get("promise_items")
            if not isinstance(items, list):
                stats["verdict_unresolved"] += 1
                continue
            promise_ids = [
                item.get("id") for item in items
                if isinstance(item, dict) and item.get("id") is not None
            ]
            found = {
                promise.id: promise
                for promise in db.query(Promise).filter(Promise.id.in_(tuple(promise_ids))).all()
            } if promise_ids else {}
            unresolved = False
            for item in items:
                if not isinstance(item, dict):
                    unresolved = True
                    continue
                promise = found.get(item.get("id"))
                if promise is None:
                    unresolved = True
                    continue
                action_record = _promise_action_record(db, promise)
                if item.get("status") != promise.status:
                    item["status"] = promise.status
                    changed = True
                if item.get("action_record") != action_record:
                    item["action_record"] = action_record
                    changed = True
            if unresolved:
                stats["verdict_unresolved"] += 1
        else:
            promise_id = payload.get("promise_id")
            promise = db.query(Promise).filter(Promise.id == promise_id).first() if promise_id is not None else None
            if promise is None:
                stats["verdict_unresolved"] += 1
                continue
            current = {
                "promise_status": promise.status,
                "promise_progress": promise.progress,
                "promise_action_record": _promise_action_record(db, promise),
            }
            for key, value in current.items():
                if payload.get(key) != value:
                    payload[key] = value
                    changed = True

        if changed:
            row.payload_json = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            stats["verdict_updated"] += 1

    db.flush()
    return stats


def _person(db: Session, person_id: str, fallback_name: str | None = None) -> dict[str, Any]:
    member = db.query(TrackedMember).filter(TrackedMember.person_id == person_id).first()
    if member is not None:
        return {
            "person_id": member.person_id,
            "display_name": member.display_name,
            "party": member.party,
            "state": member.state,
            "chamber": member.chamber,
            "photo_url": member.photo_url,
        }
    return {
        "person_id": person_id,
        "display_name": fallback_name or person_id.replace("_", " ").title(),
        "party": None,
        "state": None,
        "chamber": None,
        "photo_url": None,
    }


def _option_label(market: ForecastMarket, option_key: str | None) -> str | None:
    if option_key is None:
        return None
    for option in market.options_json or []:
        if str(option.get("key")) == str(option_key):
            return str(option.get("label") or option_key)
    return str(option_key)


def _forecast_open_key(market: ForecastMarket) -> str:
    return f"forecast-opened:{_digest(market.market_type, market.subject_id)}"


def _external_forecast_key(market: ExternalForecastMarket) -> str:
    return f"external-forecast:{_digest(market.provider, market.provider_market_id)}"


def _promise_group_key(promise: Promise) -> str:
    created = _utc(promise.created_at)
    return f"promise-batch:{_digest(promise.person_id)}:{created:%Y%m%d}"


def _promise_evidence_key(promise: Promise, milestone: Milestone) -> str:
    promise_identity = _digest(promise.person_id, promise.source_url, promise.title)
    evidence_identity = _digest(milestone.evidence_url, milestone.title)
    return f"promise-evidence:{promise_identity}:{evidence_identity}"


def publish_forecast_opened(
    db: Session,
    market: ForecastMarket,
    *,
    backfill_status: str = "live",
    publish_state: str = "published",
    suppression_reason: str | None = None,
) -> None:
    """Publish one stable opening event for a public native forecast."""

    identity = _digest(market.market_type, market.subject_id)
    issue = _issue(db, market.topic_slug)
    occurred_at = _utc(market.reviewed_at or market.created_at)
    draft = SystemEventDraft(
        event_key=_forecast_open_key(market),
        event_type="forecast_opened",
        source_type="forecast_market",
        source_record_id=f"{market.market_type}:{_digest(market.subject_id)}",
        source_label=_source_label(market.source_url, "Forecast source"),
        source_url=market.source_url,
        occurred_at=occurred_at,
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=72,
        issue_slug=issue["slug"],
        bill_id=market.subject_id if market.market_type == "bill" else None,
        payload={
            "label": "Forecast opened",
            "headline": market.question,
            "summary": "A source-backed civic forecast is now open for public predictions. No money, prizes, or payouts are involved.",
            "issue": issue,
            "forecast_market_id": market.id,
            "forecast_market_type": market.market_type,
            "forecast_status": "open",
            "forecast_question": market.question,
            "forecast_options": market.options_json or [],
            "forecast_closes_at": _utc(market.closes_at).isoformat(),
            "forecast_resolves_at": _utc(market.resolves_at).isoformat() if market.resolves_at else None,
            "forecast_resolution_criteria": market.resolution_criteria,
            "forecast_path": "/forecasts",
        },
    )
    publish_system_event(db, draft)


def publish_forecast_resolved(
    db: Session,
    market: ForecastMarket,
    *,
    backfill_status: str = "live",
    publish_state: str = "published",
    suppression_reason: str | None = None,
) -> None:
    """Publish an immutable resolution/correction state for a native market."""

    identity = _digest(market.market_type, market.subject_id)
    outcome = _option_label(market, market.resolved_option)
    issue = _issue(db, market.topic_slug)
    status = market.status if market.status in {"resolved", "void"} else "resolved"
    version = _digest(status, market.resolved_option, market.resolution_source_url, market.resolution_reason, length=12)
    source_url = market.resolution_source_url or market.source_url
    label = "Forecast resolved" if status == "resolved" else "Forecast voided"
    headline = f"{market.question} — {outcome}" if outcome else f"{market.question} — {label}"
    draft = SystemEventDraft(
        event_key=f"forecast-result:{identity}:{version}",
        event_type="forecast_resolved",
        source_type="forecast_resolution",
        source_record_id=f"{identity}:{version}",
        source_label=_source_label(source_url, "Resolution source"),
        source_url=source_url,
        occurred_at=_utc(market.resolved_at),
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=88,
        issue_slug=issue["slug"],
        bill_id=market.subject_id if market.market_type == "bill" else None,
        payload={
            "label": label,
            "headline": headline,
            "summary": market.resolution_reason or "The forecast was finalized against its published resolution criteria.",
            "issue": issue,
            "forecast_market_id": market.id,
            "forecast_market_type": market.market_type,
            "forecast_status": status,
            "forecast_question": market.question,
            "forecast_options": market.options_json or [],
            "forecast_resolved_option": outcome,
            "forecast_resolution_reason": market.resolution_reason,
            "forecast_path": "/forecasts",
        },
    )
    publish_system_event(db, draft)


def publish_external_forecast_opened(
    db: Session,
    market: ExternalForecastMarket,
    *,
    backfill_status: str = "live",
    publish_state: str = "published",
    suppression_reason: str | None = None,
) -> None:
    identity = _digest(market.provider, market.provider_market_id)
    issue = _issue(db, market.category)
    options = [
        {"key": str(label).lower().replace(" ", "-"), "label": str(label), "probability": float(probability)}
        for label, probability in zip(market.outcomes_json or [], market.implied_probabilities_json or [])
    ]
    draft = SystemEventDraft(
        event_key=_external_forecast_key(market),
        event_type="forecast_opened",
        source_type="external_forecast_market",
        source_record_id=f"{market.provider}:{_digest(market.provider_market_id)}",
        source_label=market.provider.title(),
        source_url=market.source_url,
        occurred_at=_utc(market.published_at or market.created_at),
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=68,
        issue_slug=issue["slug"],
        payload={
            "label": f"{market.provider.title()} forecast",
            "headline": market.question,
            "summary": "An external market-implied probability passed the platform's quality checks. It is a market signal, not a public-opinion poll.",
            "issue": issue,
            "forecast_external_id": market.id,
            "forecast_provider": market.provider,
            "forecast_status": "open",
            "forecast_question": market.question,
            "forecast_options": options,
            "forecast_closes_at": _utc(market.closes_at).isoformat(),
            "forecast_path": f"/forecasts?source={market.provider}",
        },
    )
    publish_system_event(db, draft)


def publish_external_forecast_movement(
    db: Session,
    market: ExternalForecastMarket,
    previous: Iterable[float],
    current: Iterable[float],
    *,
    observed_at: datetime,
) -> bool:
    """Publish only a movement of at least ten percentage points."""

    before = [float(value) for value in previous]
    after = [float(value) for value in current]
    if len(before) != len(after) or not before:
        return False
    deltas = [new - old for old, new in zip(before, after)]
    if max(abs(delta) for delta in deltas) < MATERIAL_MOVEMENT:
        return False
    labels = [str(value) for value in market.outcomes_json or []]
    largest = max(range(len(deltas)), key=lambda index: abs(deltas[index]))
    direction = "rose" if deltas[largest] > 0 else "fell"
    label = labels[largest] if largest < len(labels) else f"Option {largest + 1}"
    points = abs(deltas[largest]) * 100
    identity = _digest(market.provider, market.provider_market_id)
    movement = _digest(identity, _utc(observed_at).isoformat(), before, after, length=16)
    issue = _issue(db, market.category)
    draft = SystemEventDraft(
        event_key=f"forecast-move:{identity}:{movement}",
        event_type="forecast_movement",
        source_type="external_forecast_movement",
        source_record_id=f"{identity}:{movement}",
        source_label=market.provider.title(),
        source_url=market.source_url,
        occurred_at=_utc(observed_at),
        importance=78,
        issue_slug=issue["slug"],
        payload={
            "label": "Material forecast movement",
            "headline": f"{label} {direction} {points:.0f} percentage points",
            "summary": f"The market-implied probability for “{market.question}” changed materially since the previous observation.",
            "issue": issue,
            "forecast_external_id": market.id,
            "forecast_provider": market.provider,
            "forecast_question": market.question,
            "forecast_options": [
                {
                    "label": labels[index] if index < len(labels) else f"Option {index + 1}",
                    "probability_before": before[index],
                    "probability_after": after[index],
                    "change": deltas[index],
                }
                for index in range(len(after))
            ],
            "forecast_path": f"/forecasts?source={market.provider}",
        },
    )
    publish_system_event(db, draft)
    return True


def publish_promise_group(
    db: Session,
    promise: Promise,
    *,
    backfill_status: str = "live",
    publish_state: str = "published",
    suppression_reason: str | None = None,
) -> None:
    """Group promises added for one representative on one UTC day."""

    created = _utc(promise.created_at)
    day_start = datetime(created.year, created.month, created.day, tzinfo=timezone.utc)
    day_end = datetime.fromtimestamp(day_start.timestamp() + 86400, tz=timezone.utc)
    rows = (
        db.query(Promise)
        .filter(
            Promise.person_id == promise.person_id,
            Promise.created_at >= day_start,
            Promise.created_at < day_end,
            Promise.status != "retired",
        )
        .order_by(Promise.id.asc())
        .all()
    )
    if not rows:
        rows = [promise]
    person = _person(db, promise.person_id, promise.person_name)
    issue = _promise_group_issue(db, rows)
    count = len(rows)
    source_url = _https_source(
        next((row.source_url for row in rows if str(row.source_url or "").startswith("https://")), None),
        f"https://wethepeople.place/promises/{promise.person_id}",
    )
    draft = SystemEventDraft(
        event_key=_promise_group_key(promise),
        event_type="promise_created",
        source_type="representative_promise_batch",
        source_record_id=f"{_digest(promise.person_id)}:{created:%Y%m%d}",
        source_label=_source_label(source_url, "Promise source"),
        source_url=source_url,
        occurred_at=max(_utc(row.created_at) for row in rows),
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=66,
        issue_slug=issue["slug"],
        person_id=promise.person_id,
        payload={
            "label": "New representative promise" if count == 1 else "New representative promises",
            "headline": f"{person['display_name']} added {count} documented promise{'s' if count != 1 else ''}",
            "summary": "These public commitments are source-backed and will be updated as evidence and outcomes are reviewed.",
            "issue": issue,
            "person": person,
            "promise_person_id": promise.person_id,
            "promise_count": count,
            "promise_items": [
                {
                    "id": row.id,
                    "title": row.title,
                    "description": row.description,
                    "status": row.status,
                    "action_record": _promise_action_record(db, row),
                    "category": row.category,
                    "source_url": row.source_url,
                    "promise_date": _utc(row.promise_date).isoformat() if row.promise_date else None,
                    "path": f"/promises/{row.person_id}/{row.id}",
                }
                for row in rows
            ],
            "promise_path": f"/promises/{promise.person_id}",
        },
    )
    publish_system_event(db, draft)


def publish_promise_evidence(
    db: Session,
    promise: Promise,
    milestone: Milestone,
    *,
    backfill_status: str = "live",
    publish_state: str = "published",
    suppression_reason: str | None = None,
) -> None:
    if not str(milestone.evidence_url or "").startswith("https://"):
        return
    person = _person(db, promise.person_id, promise.person_name)
    issue = _promise_issue(db, promise, milestone.title, milestone.description)
    promise_identity = _digest(promise.person_id, promise.source_url, promise.title)
    evidence_identity = _digest(milestone.evidence_url, milestone.title)
    draft = SystemEventDraft(
        event_key=_promise_evidence_key(promise, milestone),
        event_type="promise_evidence_added",
        source_type="promise_milestone",
        source_record_id=f"{promise_identity}:{evidence_identity}",
        source_label=_source_label(milestone.evidence_url, "Evidence source"),
        source_url=milestone.evidence_url,
        occurred_at=_utc(milestone.created_at),
        publish_state=publish_state,
        suppression_reason=suppression_reason,
        backfill_status=backfill_status,
        importance=74,
        issue_slug=issue["slug"],
        person_id=promise.person_id,
        payload={
            "label": "Promise evidence added",
            "headline": f"New evidence added for: {promise.title}",
            "summary": milestone.description or milestone.title,
            "issue": issue,
            "person": person,
            "promise_id": promise.id,
            "promise_title": promise.title,
            "promise_status": promise.status,
            "promise_action_record": _promise_action_record(db, promise),
            "promise_evidence_title": milestone.title,
            "promise_evidence_status": milestone.status,
            "promise_path": f"/promises/{promise.person_id}/{promise.id}",
        },
    )
    publish_system_event(db, draft)


def reconcile_phase4_events(
    db: Session,
    *,
    candidate_limit: int = 1000,
    public_limit: int = 3,
    backfill_status: str = "live",
) -> dict[str, int]:
    """Reconcile direct-import records with strict per-stream density limits.

    Existing event decisions are never changed here. New candidates beyond the
    limit remain auditable in the ledger with ``batch_density_limit`` rather
    than appearing as dozens of consecutive public cards.
    """

    existing = {
        key
        for (key,) in db.query(SystemEvent.event_key).filter(
            SystemEvent.event_type.in_(tuple(PHASE4_EVENT_TYPES))
        ).all()
    }
    counts = {"published": 0, "suppressed": 0, "existing": 0}

    def publication(key: str, stream_published: int) -> tuple[str, str | None, int]:
        if key in existing:
            counts["existing"] += 1
            return "existing", None, stream_published
        if stream_published < public_limit:
            counts["published"] += 1
            existing.add(key)
            return "published", None, stream_published + 1
        counts["suppressed"] += 1
        existing.add(key)
        return "suppressed", "batch_density_limit", stream_published

    forecast_published = 0
    native_markets = (
        db.query(ForecastMarket)
        .filter(ForecastMarket.status.in_(("open", "resolved", "void")))
        .order_by(ForecastMarket.updated_at.desc(), ForecastMarket.id.desc())
        .limit(candidate_limit)
        .all()
    )
    for market in native_markets:
        if market.status == "open":
            key = _forecast_open_key(market)
            state, reason, forecast_published = publication(key, forecast_published)
            if state != "existing":
                publish_forecast_opened(
                    db, market, backfill_status=backfill_status,
                    publish_state=state, suppression_reason=reason,
                )
        else:
            identity = _digest(market.market_type, market.subject_id)
            version = _digest(
                market.status, market.resolved_option, market.resolution_source_url,
                market.resolution_reason, length=12,
            )
            key = f"forecast-result:{identity}:{version}"
            state, reason, forecast_published = publication(key, forecast_published)
            if state != "existing":
                publish_forecast_resolved(
                    db, market, backfill_status=backfill_status,
                    publish_state=state, suppression_reason=reason,
                )

    external_markets = (
        db.query(ExternalForecastMarket)
        .filter(ExternalForecastMarket.quality_status == "published")
        .order_by(ExternalForecastMarket.published_at.desc(), ExternalForecastMarket.id.desc())
        .limit(candidate_limit)
        .all()
    )
    for market in external_markets:
        key = _external_forecast_key(market)
        state, reason, forecast_published = publication(key, forecast_published)
        if state != "existing":
            publish_external_forecast_opened(
                db, market, backfill_status=backfill_status,
                publish_state=state, suppression_reason=reason,
            )

    promise_published = 0
    promise_rows = (
        db.query(Promise)
        .filter(Promise.status != "retired")
        .order_by(Promise.created_at.desc(), Promise.id.desc())
        .limit(candidate_limit)
        .all()
    )
    for promise in promise_rows:
        key = _promise_group_key(promise)
        state, reason, promise_published = publication(key, promise_published)
        if state != "existing":
            publish_promise_group(
                db, promise, backfill_status=backfill_status,
                publish_state=state, suppression_reason=reason,
            )

    evidence_published = 0
    evidence_rows = (
        db.query(Milestone, Promise)
        .join(Promise, Promise.id == Milestone.promise_id)
        .filter(Milestone.evidence_url.like("https://%"), Promise.status != "retired")
        .order_by(Milestone.created_at.desc(), Milestone.id.desc())
        .limit(candidate_limit)
        .all()
    )
    for milestone, promise in evidence_rows:
        key = _promise_evidence_key(promise, milestone)
        state, reason, evidence_published = publication(key, evidence_published)
        if state != "existing":
            publish_promise_evidence(
                db, promise, milestone, backfill_status=backfill_status,
                publish_state=state, suppression_reason=reason,
            )

    counts.update(audit_promise_event_topics(db))
    counts.update(audit_promise_event_verdicts(db))
    return counts


def publish_promise_status_changed(
    db: Session,
    promise: Promise,
    previous_status: str,
    *,
    occurred_at: datetime | None = None,
) -> None:
    if previous_status == promise.status or promise.status == "retired":
        return
    person = _person(db, promise.person_id, promise.person_name)
    issue = _promise_issue(db, promise)
    identity = _digest(promise.person_id, promise.source_url, promise.title)
    transition = _digest(previous_status, promise.status, length=12)
    labels = {
        "pending": "Pending",
        "in_progress": "In progress",
        "partially_fulfilled": "Partially fulfilled",
        "fulfilled": "Kept",
        "broken": "Broken",
    }
    new_label = labels.get(promise.status, promise.status.replace("_", " ").title())
    source_url = _https_source(
        promise.source_url,
        f"https://wethepeople.place/promises/{promise.person_id}/{promise.id}",
    )
    draft = SystemEventDraft(
        event_key=f"promise-status:{identity}:{transition}",
        event_type="promise_status_changed",
        source_type="representative_promise_status",
        source_record_id=f"{identity}:{transition}",
        source_label=_source_label(source_url, "Promise source"),
        source_url=source_url,
        occurred_at=_utc(occurred_at),
        importance=86 if promise.status in {"fulfilled", "broken"} else 76,
        issue_slug=issue["slug"],
        person_id=promise.person_id,
        payload={
            "label": f"Promise {new_label.lower()}",
            "headline": f"{person['display_name']}: {promise.title}",
            "summary": f"The documented promise status changed from {labels.get(previous_status, previous_status.replace('_', ' ').title())} to {new_label}.",
            "issue": issue,
            "person": person,
            "promise_id": promise.id,
            "promise_title": promise.title,
            "promise_previous_status": previous_status,
            "promise_status": promise.status,
            "promise_progress": promise.progress,
            "promise_action_record": _promise_action_record(db, promise),
            "promise_path": f"/promises/{promise.person_id}/{promise.id}",
        },
    )
    publish_system_event(db, draft)
