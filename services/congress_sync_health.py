"""Database-backed health reporting for the Congress legislation sync."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from models.database import PipelineRun

RUN_PREFIX = "congress-legislation-"
HEALTHY_STATUSES = {"success", "checkpoint"}
DEFAULT_MAX_AGE_HOURS = 8.0
RUNNING_GRACE_HOURS = 4.5


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _json_object(value: str | None) -> dict[str, Any]:
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def congress_sync_health(
    db: Session,
    *,
    now: datetime | None = None,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
) -> dict[str, Any]:
    """Return a safe, machine-readable health report for the latest run."""
    checked_at = _utc(now) or datetime.now(timezone.utc)
    latest = (
        db.query(PipelineRun)
        .filter(PipelineRun.run_id.like(f"{RUN_PREFIX}%"))
        .order_by(PipelineRun.started_at.desc())
        .first()
    )
    if latest is None:
        return {
            "healthy": False,
            "state": "never_run",
            "checked_at": checked_at.isoformat(),
            "max_age_hours": max_age_hours,
            "problems": ["No Congress legislation sync run is recorded"],
            "latest_run": None,
        }

    started_at = _utc(latest.started_at)
    finished_at = _utc(latest.finished_at)
    age_anchor = finished_at or started_at
    age_hours = (
        round((checked_at - age_anchor).total_seconds() / 3600, 2)
        if age_anchor is not None
        else None
    )
    problems: list[str] = []
    running_within_grace = (
        latest.status == "running"
        and age_hours is not None
        and age_hours <= RUNNING_GRACE_HOURS
    )
    if latest.status not in HEALTHY_STATUSES and not running_within_grace:
        problems.append(f"Latest run status is {latest.status}")
    if age_hours is None:
        problems.append("Latest run has no usable timestamp")
    elif age_hours > max_age_hours:
        problems.append(
            f"Latest run is {age_hours:.2f} hours old; maximum is {max_age_hours:.2f}"
        )

    return {
        "healthy": not problems,
        "state": "healthy" if not problems else "unhealthy",
        "checked_at": checked_at.isoformat(),
        "max_age_hours": max_age_hours,
        "problems": problems,
        "latest_run": {
            "run_id": latest.run_id,
            "status": latest.status,
            "started_at": started_at.isoformat() if started_at else None,
            "finished_at": finished_at.isoformat() if finished_at else None,
            "age_hours": age_hours,
            "counts": _json_object(latest.counts_json),
            "has_error": bool(latest.error),
        },
    }
