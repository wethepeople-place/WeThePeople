"""Controlled release of source-verified density-limited system events.

Phase 6 never republishes records rejected for quality or materiality. It only
releases live or historical events whose sole suppression reason was the
feed-density guardrail.
The caller owns the transaction so a release and its audit row commit together.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable
from uuid import uuid4

from sqlalchemy.orm import Session

from models.phase6_models import SystemEventBackfillRelease
from models.social_models import SystemEvent


PHASE6_RELEASE_REASON = "batch_density_limit"
PHASE6_MAX_RELEASES_PER_RUN = 5
PHASE6_MAX_RELEASES_PER_DAY = 120
PHASE6_MIN_RELEASE_INTERVAL_MINUTES = 55

# Broad feed categories are used before event-type diversity so each hourly
# batch spans as much of the civic feed as the eligible queue permits.  The
# second pass still fills the batch from distinct event types when fewer than
# five broad categories currently have qualifying records.
PHASE6_EVENT_CATEGORIES = {
    "bill_introduced": "legislation",
    "bill_committee": "legislation",
    "bill_passed_house": "legislation",
    "bill_passed_senate": "legislation",
    "bill_passed_congress": "legislation",
    "bill_sent_to_president": "legislation",
    "bill_enacted": "legislation",
    "bill_vetoed": "legislation",
    "member_sponsored": "legislation",
    "roll_call_vote": "votes",
    "donation_batch": "money",
    "congressional_trade_batch": "money",
    "lobbying_filing": "money",
    "government_contract_award": "money",
    "enforcement_action": "money",
    "forecast_opened": "forecasts",
    "forecast_resolved": "forecasts",
    "forecast_movement": "forecasts",
    "promise_created": "promises",
    "promise_evidence_added": "promises",
    "promise_status_changed": "promises",
    "petition_launched": "petitions",
    "petition_milestone": "petitions",
    "petition_updated": "petitions",
    "product_recall": "accountability",
    "sanctions_match": "accountability",
    "sec_filing_batch": "accountability",
    "emissions_report": "accountability",
    "fara_registration_batch": "accountability",
    "regulatory_comment": "accountability",
    "state_bill_update": "accountability",
    "anomaly_detected": "accountability",
    "closed_influence_loop": "accountability",
    "major_insider_trade": "accountability",
    "health_safety_alert": "accountability",
    "consumer_complaint_spike": "accountability",
    "major_court_event": "accountability",
}


@dataclass(frozen=True)
class Phase6BackfillPolicy:
    """Hard limits for one controlled historical release."""

    total_limit: int = 3
    per_type_limit: int = 1
    daily_limit: int = 3
    min_importance: int = 60
    max_age_days: int = 730
    event_types: tuple[str, ...] = ()


def _utc(value: datetime | None) -> datetime:
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _validate_policy(policy: Phase6BackfillPolicy) -> None:
    if not 1 <= policy.total_limit <= PHASE6_MAX_RELEASES_PER_RUN:
        raise ValueError(f"total_limit must be between 1 and {PHASE6_MAX_RELEASES_PER_RUN}")
    if not 1 <= policy.per_type_limit <= policy.total_limit:
        raise ValueError("per_type_limit must be between 1 and total_limit")
    if not 1 <= policy.daily_limit <= PHASE6_MAX_RELEASES_PER_DAY:
        raise ValueError(f"daily_limit must be between 1 and {PHASE6_MAX_RELEASES_PER_DAY}")
    if not 0 <= policy.min_importance <= 100:
        raise ValueError("min_importance must be between 0 and 100")
    if not 1 <= policy.max_age_days <= 3650:
        raise ValueError("max_age_days must be between 1 and 3650")
    if any(not value.strip() or len(value) > 80 for value in policy.event_types):
        raise ValueError("event_types must contain valid event type names")


def _daily_release_count(db: Session, *, as_of: datetime) -> int:
    window_start = as_of - timedelta(hours=24)
    return (
        db.query(SystemEventBackfillRelease)
        .filter(SystemEventBackfillRelease.released_at >= window_start)
        .count()
    )


def _recent_release_count(db: Session, *, as_of: datetime) -> int:
    """Keep redundant schedulers from publishing twice in the same hour."""

    window_start = as_of - timedelta(minutes=PHASE6_MIN_RELEASE_INTERVAL_MINUTES)
    return (
        db.query(SystemEventBackfillRelease)
        .filter(SystemEventBackfillRelease.released_at >= window_start)
        .count()
    )


def _eligible_events(
    db: Session,
    *,
    policy: Phase6BackfillPolicy,
    as_of: datetime,
    scan_limit: int,
) -> list[SystemEvent]:
    cutoff = as_of - timedelta(days=policy.max_age_days)
    released_keys = db.query(SystemEventBackfillRelease.event_key)
    query = db.query(SystemEvent).filter(
        SystemEvent.publish_state == "suppressed",
        SystemEvent.suppression_reason == PHASE6_RELEASE_REASON,
        # Density-limited rows are the durable release queue.  Daily
        # reconcilers create current overflow as ``live`` while deployment
        # imports use ``backfilled``; excluding live rows left hundreds of
        # auditable events permanently stranded in the admin ledger.
        SystemEvent.backfill_status.in_(("live", "backfilled")),
        SystemEvent.published_at.is_(None),
        SystemEvent.importance >= policy.min_importance,
        SystemEvent.occurred_at >= cutoff,
        SystemEvent.occurred_at <= as_of,
        ~SystemEvent.event_key.in_(released_keys),
    )
    if policy.event_types:
        query = query.filter(SystemEvent.event_type.in_(tuple(policy.event_types)))
    return (
        query.order_by(
            SystemEvent.importance.desc(),
            SystemEvent.occurred_at.desc(),
            SystemEvent.event_key.asc(),
        )
        .limit(scan_limit)
        .all()
    )


def _diversified(candidates: Iterable[SystemEvent], *, limit: int, per_type_limit: int) -> list[SystemEvent]:
    candidate_rows = list(candidates)
    selected: list[SystemEvent] = []
    selected_keys: set[str] = set()
    categories: set[str] = set()
    per_type: dict[str, int] = {}

    # First take the strongest candidate from each broad feed category.
    for row in candidate_rows:
        category = PHASE6_EVENT_CATEGORIES.get(row.event_type, row.event_type)
        if category in categories:
            continue
        if per_type.get(row.event_type, 0) >= per_type_limit:
            continue
        selected.append(row)
        selected_keys.add(row.event_key)
        categories.add(category)
        per_type[row.event_type] = per_type.get(row.event_type, 0) + 1
        if len(selected) >= limit:
            return selected

    # If the queue does not contain enough broad categories, fill the batch
    # with other event types while preserving the configured per-type limit.
    for row in candidate_rows:
        if row.event_key in selected_keys:
            continue
        if per_type.get(row.event_type, 0) >= per_type_limit:
            continue
        selected.append(row)
        selected_keys.add(row.event_key)
        per_type[row.event_type] = per_type.get(row.event_type, 0) + 1
        if len(selected) >= limit:
            break
    return selected


def run_phase6_historical_backfill(
    db: Session,
    *,
    policy: Phase6BackfillPolicy | None = None,
    apply: bool = False,
    as_of: datetime | None = None,
    run_id: str | None = None,
) -> dict[str, object]:
    """Plan or apply one bounded release from the durable event ledger."""

    policy = policy or Phase6BackfillPolicy()
    _validate_policy(policy)
    now = _utc(as_of)
    release_run_id = run_id or uuid4().hex
    released_last_24h = _daily_release_count(db, as_of=now)
    released_in_cadence_window = _recent_release_count(db, as_of=now)
    available_today = max(0, policy.daily_limit - released_last_24h)
    cadence_blocked = released_in_cadence_window > 0
    release_limit = 0 if cadence_blocked else min(policy.total_limit, available_today)

    candidates: list[SystemEvent] = []
    selected: list[SystemEvent] = []
    if release_limit:
        # Search deeply enough to find lower-volume categories even when a
        # high-volume source dominates the top of the importance queue.
        scan_limit = 1000
        candidates = _eligible_events(
            db,
            policy=policy,
            as_of=now,
            scan_limit=scan_limit,
        )
        selected = _diversified(
            candidates,
            limit=release_limit,
            per_type_limit=policy.per_type_limit,
        )

    released: list[dict[str, object]] = []
    for row in selected:
        released.append({
            "event_key": row.event_key,
            "event_type": row.event_type,
            "importance": row.importance,
            "occurred_at": _utc(row.occurred_at).isoformat(),
        })
        if not apply:
            continue
        prior_reason = row.suppression_reason or PHASE6_RELEASE_REASON
        row.publish_state = "published"
        row.suppression_reason = None
        # Preserve whether the event came from a live reconciler or a
        # historical import; publication should not rewrite provenance.
        row.published_at = now
        row.updated_at = now
        db.add(SystemEventBackfillRelease(
            event_key=row.event_key,
            event_type=row.event_type,
            run_id=release_run_id,
            prior_suppression_reason=prior_reason,
            released_at=now,
        ))

    if apply:
        db.flush()

    return {
        "mode": "apply" if apply else "dry_run",
        "run_id": release_run_id,
        "released": len(released),
        "released_last_24h_before_run": released_last_24h,
        "released_in_cadence_window": released_in_cadence_window,
        "cadence_blocked": cadence_blocked,
        "daily_limit": policy.daily_limit,
        "remaining_daily_capacity": max(0, available_today - len(released)),
        "eligible_scanned": len(candidates),
        "events": released,
    }
