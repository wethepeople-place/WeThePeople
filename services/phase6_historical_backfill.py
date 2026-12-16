"""Controlled release of source-verified historical system events.

Phase 6 never republishes records rejected for quality or materiality. It only
releases events whose sole suppression reason was the feed-density guardrail.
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
PHASE6_MAX_RELEASES_PER_DAY = 24
PHASE6_MIN_RELEASE_INTERVAL_MINUTES = 55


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
        SystemEvent.backfill_status == "backfilled",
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
    selected: list[SystemEvent] = []
    per_type: dict[str, int] = {}
    for row in candidates:
        if per_type.get(row.event_type, 0) >= per_type_limit:
            continue
        selected.append(row)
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
        scan_limit = min(1000, max(100, release_limit * policy.per_type_limit * 20))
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
        row.backfill_status = "backfilled"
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
