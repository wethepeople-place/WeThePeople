import json
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from models.database import Base, PipelineRun
from services.congress_sync_health import congress_sync_health


@pytest.mark.parametrize(("healthy", "status"), [(True, 200), (False, 503)])
def test_public_monitor_exposes_only_health(client, monkeypatch, healthy, status):
    monkeypatch.setattr(
        "routers.common.congress_sync_health",
        lambda db: {"healthy": healthy, "latest_run": {"run_id": "internal"}},
    )

    response = client.get("/health/congress-sync")

    assert response.status_code == status
    assert response.json() == {"healthy": healthy}
    assert "no-store" in response.headers["cache-control"].split(", ")


def _session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def test_health_reports_recent_success_counts():
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    with _session() as db:
        db.add(PipelineRun(
            run_id="congress-legislation-ok",
            started_at=now - timedelta(minutes=5),
            finished_at=now - timedelta(minutes=2),
            status="success",
            counts_json=json.dumps({"created": 2, "updated": 4}),
        ))
        db.commit()
        report = congress_sync_health(db, now=now)

    assert report["healthy"] is True
    assert report["latest_run"]["counts"] == {"created": 2, "updated": 4}
    assert report["latest_run"]["has_error"] is False


def test_health_rejects_stale_or_failed_latest_run():
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    with _session() as db:
        db.add(PipelineRun(
            run_id="congress-legislation-failed",
            started_at=now - timedelta(hours=10),
            finished_at=now - timedelta(hours=9),
            status="failed",
            error="source unavailable",
        ))
        db.commit()
        report = congress_sync_health(db, now=now, max_age_hours=8)

    assert report["healthy"] is False
    assert any("status is failed" in item for item in report["problems"])
    assert any("maximum is 8.00" in item for item in report["problems"])
    assert report["latest_run"]["has_error"] is True


def test_health_allows_recent_run_in_progress():
    now = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
    with _session() as db:
        db.add(PipelineRun(
            run_id="congress-legislation-running",
            started_at=now - timedelta(minutes=20),
            status="running",
        ))
        db.commit()
        report = congress_sync_health(db, now=now)

    assert report["healthy"] is True
    assert report["latest_run"]["status"] == "running"


def test_health_rejects_missing_run():
    with _session() as db:
        report = congress_sync_health(db)

    assert report["healthy"] is False
    assert report["state"] == "never_run"
