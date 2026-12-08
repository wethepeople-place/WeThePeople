"""Public-safe health reporting for legislative activity importers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from models.database import PipelineRun


SOURCE_JOBS = (
    {
        "job": "sync_congress_legislation",
        "label": "Congress.gov bill actions",
        "run_prefix": "congress-legislation-",
        "expected_interval_hours": 6,
    },
    {
        "job": "sync_votes",
        "label": "House roll calls",
        "run_prefix": "house-votes-",
        "expected_interval_hours": 24,
    },
    {
        "job": "sync_senate_votes",
        "label": "Senate roll calls",
        "run_prefix": "senate-votes-",
        "expected_interval_hours": 24,
    },
)

HEALTHY_STATUSES = {"success", "checkpoint"}
FAILED_STATUSES = {"failed", "partial", "error", "timeout"}


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def activity_source_health(
    db: Session,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return the latest durable run state for each activity data source.

    Runs are read from ``pipeline_runs`` instead of FastScheduler's private JSON
    format. A source becomes overdue after two missed intervals so a normal
    timer delay does not briefly mark a healthy importer as stale.
    """
    checked_at = _utc(now) or datetime.now(timezone.utc)
    sources: list[dict[str, Any]] = []

    for config in SOURCE_JOBS:
        latest = (
            db.query(PipelineRun)
            .filter(PipelineRun.run_id.like(f"{config['run_prefix']}%"))
            .order_by(PipelineRun.started_at.desc())
            .first()
        )
        last_run = _utc(latest.finished_at or latest.started_at) if latest else None
        raw_status = str(latest.status or "unknown").lower() if latest else "unknown"
        age_hours = (
            (checked_at - last_run).total_seconds() / 3600
            if last_run is not None
            else None
        )
        overdue = (
            age_hours is not None
            and age_hours > float(config["expected_interval_hours"]) * 2
        )

        if latest is None:
            status = "unknown"
        elif raw_status in FAILED_STATUSES:
            status = "failed"
        elif overdue:
            status = "overdue"
        elif raw_status in HEALTHY_STATUSES or raw_status == "running":
            status = "healthy"
        else:
            status = "unknown"

        sources.append({
            "job": config["job"],
            "label": config["label"],
            "status": status,
            "last_run": last_run.isoformat() if last_run else None,
            "expected_interval_hours": config["expected_interval_hours"],
        })

    return sources

