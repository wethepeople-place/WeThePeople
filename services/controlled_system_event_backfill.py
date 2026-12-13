"""Phase 6: bounded historical reconciliation without flooding the feed."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from models.social_models import SystemEvent
from services.forecast_promise_system_events import reconcile_phase4_events
from services.government_system_events import backfill_government_events
from services.influence_system_events import backfill_donation_events
from services.phase3_influence_system_events import reconcile_phase3_influence_events
from services.phase5_emission_events import reconcile_phase5_emission_events
from services.phase5_fara_events import reconcile_phase5_fara_events
from services.phase5_remaining_system_events import reconcile_phase5_remaining_events
from services.phase5_sec_events import reconcile_phase5_sec_filing_events
from services.phase5_system_events import reconcile_phase5_recall_events, reconcile_phase5_sanction_events


def _result(value: Any) -> Any:
    return asdict(value) if is_dataclass(value) else value


def _apply_publication_guards(
    db: Session,
    *,
    existing_keys: set[str],
    max_public_per_type: int,
    max_public_total: int,
) -> dict[str, Any]:
    db.flush()
    created = db.query(SystemEvent).filter(SystemEvent.event_key.notin_(tuple(existing_keys))).all() if existing_keys else db.query(SystemEvent).all()
    published = [event for event in created if event.publish_state == "published"]
    by_type: dict[str, list[SystemEvent]] = defaultdict(list)
    for event in published:
        by_type[event.event_type].append(event)

    keep: list[SystemEvent] = []
    suppressed_by_type: dict[str, int] = defaultdict(int)
    for event_type, events in by_type.items():
        events.sort(
            key=lambda event: (event.importance or 0, event.occurred_at or datetime.min.replace(tzinfo=timezone.utc), event.id),
            reverse=True,
        )
        keep.extend(events[:max_public_per_type])
        for event in events[max_public_per_type:]:
            event.publish_state = "suppressed"
            event.suppression_reason = "controlled_backfill_type_limit"
            event.published_at = None
            suppressed_by_type[event_type] += 1

    keep.sort(
        key=lambda event: (event.importance or 0, event.occurred_at or datetime.min.replace(tzinfo=timezone.utc), event.id),
        reverse=True,
    )
    for event in keep[max_public_total:]:
        event.publish_state = "suppressed"
        event.suppression_reason = "controlled_backfill_total_limit"
        event.published_at = None
        suppressed_by_type[event.event_type] += 1

    final_public = [event for event in created if event.publish_state == "published"]
    return {
        "created": len(created),
        "published": len(final_public),
        "suppressed": len(created) - len(final_public),
        "published_event_keys": [event.event_key for event in sorted(final_public, key=lambda item: item.event_key)],
        "guard_suppressed_by_type": dict(sorted(suppressed_by_type.items())),
    }


def run_controlled_backfill(
    db: Session,
    *,
    candidate_limit: int = 250,
    max_public_per_type: int = 1,
    max_public_total: int = 12,
) -> dict[str, Any]:
    """Reconcile the newest candidates, then enforce hard release caps.

    Every publisher keeps its normal source, recency, and materiality checks.
    Phase 6 adds a second guard over *new* durable events only; existing public
    identities and engagement are never demoted or republished.
    """

    existing_keys = {key for (key,) in db.query(SystemEvent.event_key).all()}
    limit = max(1, min(candidate_limit, 1000))
    per_type = max(0, min(max_public_per_type, 5))
    total = max(0, min(max_public_total, 25))

    streams = {
        "government": _result(backfill_government_events(db, candidate_limit=limit, backfill_status="backfilled", commit=False)),
        "donations": _result(backfill_donation_events(db, candidate_limit=limit, max_published_batches=per_type, backfill_status="backfilled", commit=False)),
        "phase3": reconcile_phase3_influence_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
        "phase4": reconcile_phase4_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
        "recalls": reconcile_phase5_recall_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
        "sanctions": reconcile_phase5_sanction_events(db, candidate_limit=min(limit, 500), public_limit=per_type, backfill_status="backfilled"),
        "sec_filings": reconcile_phase5_sec_filing_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
        "emissions": reconcile_phase5_emission_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
        "fara": reconcile_phase5_fara_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
        "phase5_remaining": reconcile_phase5_remaining_events(db, candidate_limit=limit, public_limit=per_type, backfill_status="backfilled"),
    }
    guards = _apply_publication_guards(
        db,
        existing_keys=existing_keys,
        max_public_per_type=per_type,
        max_public_total=total,
    )
    return {
        "mode": "controlled_recent_material_backfill",
        "candidate_limit_per_stream": limit,
        "max_new_public_per_event_type": per_type,
        "max_new_public_total": total,
        "streams": streams,
        "release": guards,
    }

