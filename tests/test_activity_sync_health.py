from datetime import datetime, timedelta, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from models.database import Base, PipelineRun
from services.activity_sync_health import activity_source_health


NOW = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _source(report, job):
    return next(item for item in report if item["job"] == job)


def test_activity_sources_are_unknown_before_first_recorded_run():
    db = _session()
    try:
        report = activity_source_health(db, now=NOW)
    finally:
        db.close()

    assert [item["status"] for item in report] == ["unknown", "unknown", "unknown"]


def test_activity_source_uses_latest_successful_pipeline_run():
    db = _session()
    try:
        db.add(PipelineRun(
            run_id="house-votes-test",
            started_at=NOW - timedelta(hours=2, minutes=5),
            finished_at=NOW - timedelta(hours=2),
            status="success",
        ))
        db.commit()
        source = _source(activity_source_health(db, now=NOW), "sync_votes")
    finally:
        db.close()

    assert source["status"] == "healthy"
    assert source["last_run"] == "2026-12-08T13:00:00+00:00"
    assert source["expected_interval_hours"] == 24


def test_activity_source_reports_failure_even_when_recent():
    db = _session()
    try:
        db.add(PipelineRun(
            run_id="senate-votes-test",
            started_at=NOW - timedelta(minutes=10),
            finished_at=NOW - timedelta(minutes=5),
            status="partial",
            error="one vote failed",
        ))
        db.commit()
        source = _source(activity_source_health(db, now=NOW), "sync_senate_votes")
    finally:
        db.close()

    assert source["status"] == "failed"


def test_activity_source_becomes_overdue_after_two_intervals():
    db = _session()
    try:
        db.add(PipelineRun(
            run_id="congress-legislation-test",
            started_at=NOW - timedelta(hours=13, minutes=5),
            finished_at=NOW - timedelta(hours=13),
            status="checkpoint",
        ))
        db.commit()
        source = _source(activity_source_health(db, now=NOW), "sync_congress_legislation")
    finally:
        db.close()

    assert source["status"] == "overdue"

