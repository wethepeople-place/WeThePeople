"""Idempotent publication primitives for durable system-generated posts."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, time, timezone
import json
from typing import Any, Iterable

from sqlalchemy import case, func
from sqlalchemy.orm import Session

from models.social_models import SystemEvent, SystemEventSourceControl


PUBLISH_STATES = {"pending", "published", "suppressed"}
BACKFILL_STATES = {"live", "backfilled", "pending", "failed"}
DEFAULT_SOURCE_DAILY_PUBLISH_CAP = 10
EVENT_DRIVEN_SOURCE_TYPES = frozenset({
    "community_petition",
    "promise_milestone",
    "representative_promise_status",
})


@dataclass(frozen=True)
class SystemEventDraft:
    event_key: str
    event_type: str
    source_type: str
    source_record_id: str
    source_label: str
    source_url: str
    occurred_at: datetime
    payload: dict[str, Any] = field(default_factory=dict)
    publish_state: str = "published"
    suppression_reason: str | None = None
    backfill_status: str = "live"
    payload_version: int = 1
    importance: int = 0
    issue_slug: str | None = None
    bill_id: str | None = None
    person_id: str | None = None


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _validate(draft: SystemEventDraft) -> None:
    if not draft.event_key or len(draft.event_key) > 100:
        raise ValueError("event_key must contain 1 to 100 characters")
    if not draft.event_type or not draft.source_type or not draft.source_record_id:
        raise ValueError("event_type and source identity are required")
    if draft.publish_state not in PUBLISH_STATES:
        raise ValueError(f"Unsupported publish_state: {draft.publish_state}")
    if draft.backfill_status not in BACKFILL_STATES:
        raise ValueError(f"Unsupported backfill_status: {draft.backfill_status}")
    if draft.publish_state == "suppressed" and not draft.suppression_reason:
        raise ValueError("suppressed events require a suppression_reason")
    if draft.publish_state != "suppressed" and draft.suppression_reason:
        raise ValueError("only suppressed events may have a suppression_reason")
    if not draft.source_url.startswith("https://"):
        raise ValueError("system event sources must use HTTPS")


def _values(draft: SystemEventDraft, now: datetime) -> dict[str, Any]:
    _validate(draft)
    return {
        "event_key": draft.event_key,
        "event_type": draft.event_type,
        "source_type": draft.source_type,
        "source_record_id": draft.source_record_id,
        "source_label": draft.source_label,
        "source_url": draft.source_url,
        "publish_state": draft.publish_state,
        "suppression_reason": draft.suppression_reason,
        "backfill_status": draft.backfill_status,
        "payload_json": json.dumps(draft.payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        "payload_version": draft.payload_version,
        "importance": draft.importance,
        "issue_slug": draft.issue_slug,
        "bill_id": draft.bill_id,
        "person_id": draft.person_id,
        "occurred_at": _utc(draft.occurred_at),
        "published_at": now if draft.publish_state == "published" else None,
        "last_seen_at": now,
        "updated_at": now,
    }


def _dialect_insert(db: Session):
    dialect = db.get_bind().dialect.name
    if dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert

        return insert
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert

        return insert
    return None


def mark_sources_reconciled(
    db: Session,
    source_types: Iterable[str],
    *,
    reconciled_at: datetime | None = None,
) -> int:
    """Record a successful source check even when it produced no new events.

    Event ``last_seen_at`` describes individual source records.  This heartbeat
    describes the reconciler itself, so a quiet source is not reported as stale
    after a successful scheduled run.
    """

    source_types = tuple(sorted(set(source_types)))
    if not source_types:
        return 0
    checked_at = _utc(reconciled_at or datetime.now(timezone.utc))
    controls = (
        db.query(SystemEventSourceControl)
        .filter(SystemEventSourceControl.source_type.in_(source_types))
        .all()
    )
    for control in controls:
        control.last_reconciled_at = checked_at
    db.flush()
    return len(controls)


def _apply_source_controls(
    db: Session,
    drafts: list[SystemEventDraft],
    now: datetime,
) -> list[SystemEventDraft]:
    """Apply administrator guardrails only to newly publishable events."""

    source_labels: dict[str, str] = {}
    for draft in drafts:
        source_labels.setdefault(draft.source_type, draft.source_label)
    source_types = tuple(source_labels)
    controls = {
        row.source_type: row
        for row in db.query(SystemEventSourceControl)
        .filter(SystemEventSourceControl.source_type.in_(source_types))
        .all()
    }

    # New sources are safe by default.  The row is created in the same
    # transaction as the import, so the first batch cannot flood the public
    # feed before an administrator has a chance to configure it.
    for source_type in sorted(set(source_types) - set(controls)):
        control = SystemEventSourceControl(
            source_type=source_type,
            source_label=source_labels[source_type],
            daily_publish_cap=DEFAULT_SOURCE_DAILY_PUBLISH_CAP,
        )
        db.add(control)
        controls[source_type] = control
    db.flush()

    event_keys = tuple(draft.event_key for draft in drafts)
    existing_states = dict(
        db.query(SystemEvent.event_key, SystemEvent.publish_state)
        .filter(SystemEvent.event_key.in_(event_keys))
        .all()
    )
    day_start = datetime.combine(now.date(), time.min, tzinfo=timezone.utc)
    published_today = {
        source_type: count
        for source_type, count in (
            db.query(SystemEvent.source_type, func.count(SystemEvent.id))
            .filter(
                SystemEvent.source_type.in_(tuple(controls)),
                SystemEvent.publish_state == "published",
                SystemEvent.published_at >= day_start,
            )
            .group_by(SystemEvent.source_type)
            .all()
        )
    }

    guarded: list[SystemEventDraft] = []
    for draft in drafts:
        control = controls.get(draft.source_type)
        if (
            control is None
            or draft.publish_state != "published"
            or existing_states.get(draft.event_key) == "published"
        ):
            guarded.append(draft)
            continue
        if control.is_paused:
            guarded.append(replace(
                draft,
                publish_state="suppressed",
                suppression_reason="source_paused",
            ))
            continue
        cap = control.daily_publish_cap
        used = published_today.get(draft.source_type, 0)
        if cap is not None and used >= cap:
            guarded.append(replace(
                draft,
                publish_state="suppressed",
                suppression_reason="daily_source_cap",
            ))
            continue
        published_today[draft.source_type] = used + 1
        guarded.append(draft)
    return guarded


def publish_system_events(db: Session, drafts: Iterable[SystemEventDraft]) -> list[SystemEvent]:
    """Create or refresh events without changing their public identities.

    SQLite and PostgreSQL use a single conflict-safe upsert per batch.  The
    caller owns the transaction so imports can publish their source rows and
    system events atomically.
    """

    ordered: dict[str, SystemEventDraft] = {}
    for draft in drafts:
        ordered[draft.event_key] = draft
    if not ordered:
        return []

    now = datetime.now(timezone.utc)
    guarded_drafts = _apply_source_controls(db, list(ordered.values()), now)
    value_rows = [_values(draft, now) for draft in guarded_drafts]
    insert_factory = _dialect_insert(db)
    batch_size = 200

    if insert_factory is not None:
        for start in range(0, len(value_rows), batch_size):
            batch = value_rows[start:start + batch_size]
            statement = insert_factory(SystemEvent).values(batch)
            excluded = statement.excluded
            statement = statement.on_conflict_do_update(
                index_elements=["event_key"],
                set_={
                    "event_type": excluded.event_type,
                    "source_type": excluded.source_type,
                    "source_record_id": excluded.source_record_id,
                    "source_label": excluded.source_label,
                    "source_url": excluded.source_url,
                    "publish_state": excluded.publish_state,
                    "suppression_reason": excluded.suppression_reason,
                    "backfill_status": case(
                        (SystemEvent.backfill_status == "live", "live"),
                        else_=excluded.backfill_status,
                    ),
                    "payload_json": excluded.payload_json,
                    "payload_version": excluded.payload_version,
                    "importance": excluded.importance,
                    "issue_slug": excluded.issue_slug,
                    "bill_id": excluded.bill_id,
                    "person_id": excluded.person_id,
                    "occurred_at": excluded.occurred_at,
                    "published_at": case(
                        (
                            excluded.publish_state == "published",
                            func.coalesce(SystemEvent.published_at, excluded.published_at),
                        ),
                        else_=SystemEvent.published_at,
                    ),
                    "last_seen_at": excluded.last_seen_at,
                    "updated_at": excluded.updated_at,
                },
            )
            db.execute(statement)
    else:
        existing = {
            row.event_key: row
            for row in db.query(SystemEvent).filter(SystemEvent.event_key.in_(tuple(ordered))).all()
        }
        for values in value_rows:
            row = existing.get(values["event_key"])
            if row is None:
                db.add(SystemEvent(**values))
                continue
            for key, value in values.items():
                if key == "published_at" and row.published_at is not None:
                    continue
                if key == "backfill_status" and row.backfill_status == "live":
                    continue
                setattr(row, key, value)

    db.flush()
    rows: dict[str, SystemEvent] = {}
    keys = tuple(ordered)
    for start in range(0, len(keys), batch_size):
        for row in db.query(SystemEvent).filter(SystemEvent.event_key.in_(keys[start:start + batch_size])).all():
            rows[row.event_key] = row
    return [rows[key] for key in keys if key in rows]


def publish_system_event(db: Session, draft: SystemEventDraft) -> SystemEvent:
    """Publish one event idempotently and return its durable ledger row."""

    rows = publish_system_events(db, [draft])
    if not rows:  # pragma: no cover - defensive; validated drafts always return
        raise RuntimeError("System event publisher did not return a durable row")
    return rows[0]
