from datetime import datetime, timedelta, timezone

import pytest

from jobs.scheduler import JOB_REGISTRY
from models.phase6_models import SystemEventBackfillRelease
from models.social_models import SystemEvent
from services.phase6_historical_backfill import Phase6BackfillPolicy, run_phase6_historical_backfill
from services.system_events import SystemEventDraft, publish_system_event


NOW = datetime(2026, 12, 13, 14, 0, tzinfo=timezone.utc)


def _event(db_session, suffix, event_type, *, importance=75, days_old=10, reason="batch_density_limit", status="backfilled"):
    row = publish_system_event(db_session, SystemEventDraft(
        event_key=f"phase6-test:{suffix}",
        event_type=event_type,
        source_type="phase6_test",
        source_record_id=suffix,
        source_label="Official test source",
        source_url=f"https://example.gov/{suffix}",
        occurred_at=NOW - timedelta(days=days_old),
        payload={"headline": f"Phase 6 {suffix}", "summary": "Source-backed test event."},
        publish_state="suppressed",
        suppression_reason=reason,
        backfill_status=status,
        importance=importance,
    ))
    db_session.flush()
    return row


def test_phase6_releases_only_density_limited_diversified_material_events(db_session):
    rows = [
        _event(db_session, "recall-high", "product_recall", importance=95),
        _event(db_session, "recall-second", "product_recall", importance=90),
        _event(db_session, "sec-high", "sec_filing_batch", importance=88),
        _event(db_session, "fara-high", "fara_registration_batch", importance=82),
        _event(db_session, "low", "sanctions_match", importance=40),
        _event(db_session, "stale", "forecast_opened", importance=99, days_old=900),
        _event(db_session, "quality", "promise_created", importance=99, reason="below_materiality_threshold"),
        _event(db_session, "live", "donation_batch", importance=99, status="live"),
    ]
    db_session.commit()
    policy = Phase6BackfillPolicy(total_limit=3, per_type_limit=1, daily_limit=3, min_importance=60, max_age_days=730)

    dry_run = run_phase6_historical_backfill(db_session, policy=policy, apply=False, as_of=NOW, run_id="dry-run")
    assert dry_run["released"] == 3
    assert {item["event_key"] for item in dry_run["events"]} == {
        "phase6-test:recall-high",
        "phase6-test:sec-high",
        "phase6-test:fara-high",
    }
    assert all(row.publish_state == "suppressed" for row in rows)

    applied = run_phase6_historical_backfill(db_session, policy=policy, apply=True, as_of=NOW, run_id="apply-run")
    db_session.commit()
    assert applied["released"] == 3
    assert db_session.query(SystemEventBackfillRelease).filter_by(run_id="apply-run").count() == 3
    assert db_session.query(SystemEvent).filter_by(event_key="phase6-test:recall-high").one().publish_state == "published"
    assert db_session.query(SystemEvent).filter_by(event_key="phase6-test:recall-second").one().publish_state == "suppressed"
    assert db_session.query(SystemEvent).filter_by(event_key="phase6-test:quality").one().suppression_reason == "below_materiality_threshold"

    capped = run_phase6_historical_backfill(db_session, policy=policy, apply=True, as_of=NOW, run_id="capped-run")
    db_session.commit()
    assert capped["released"] == 0
    assert capped["remaining_daily_capacity"] == 0
    assert db_session.query(SystemEventBackfillRelease).filter_by(run_id="capped-run").count() == 0

    db_session.query(SystemEventBackfillRelease).filter(SystemEventBackfillRelease.event_key.like("phase6-test:%")).delete(synchronize_session=False)
    db_session.query(SystemEvent).filter(SystemEvent.event_key.like("phase6-test:%")).delete(synchronize_session=False)
    db_session.commit()


def test_phase6_supports_five_hourly_releases_with_a_120_event_guard(db_session):
    rows = [
        _event(db_session, "hourly-recall", "product_recall", importance=100),
        _event(db_session, "hourly-trade", "congressional_trade_batch", importance=99),
        _event(db_session, "hourly-forecast", "forecast_opened", importance=98),
        _event(db_session, "hourly-promise", "promise_created", importance=97),
        _event(db_session, "hourly-vote", "roll_call_vote", importance=96),
    ]
    db_session.commit()

    result = run_phase6_historical_backfill(
        db_session,
        policy=Phase6BackfillPolicy(total_limit=5, per_type_limit=1, daily_limit=120),
        apply=False,
        as_of=NOW,
        run_id="hourly-run",
    )

    assert result["released"] == 5
    assert result["daily_limit"] == 120
    assert len({item["event_type"] for item in result["events"]}) == 5
    with pytest.raises(ValueError, match="daily_limit must be between 1 and 120"):
        run_phase6_historical_backfill(
            db_session,
            policy=Phase6BackfillPolicy(total_limit=5, per_type_limit=1, daily_limit=121),
            apply=False,
            as_of=NOW,
            run_id="over-cap-run",
        )

    for row in rows:
        db_session.delete(row)
    db_session.commit()


def test_phase6_releases_density_limited_live_reconciler_overflow(db_session):
    row = _event(db_session, "live-overflow", "lobbying_filing", importance=90, status="live")
    db_session.commit()

    result = run_phase6_historical_backfill(
        db_session,
        policy=Phase6BackfillPolicy(total_limit=1, per_type_limit=1, daily_limit=120),
        apply=True,
        as_of=NOW,
        run_id="live-overflow-run",
    )
    db_session.commit()

    assert result["released"] == 1
    assert row.publish_state == "published"
    assert row.backfill_status == "live"

    db_session.query(SystemEventBackfillRelease).filter_by(event_key=row.event_key).delete()
    db_session.delete(row)
    db_session.commit()


def test_phase6_prioritizes_broad_category_rotation_before_filling(db_session):
    rows = [
        _event(db_session, "money-trade", "congressional_trade_batch", importance=100),
        _event(db_session, "money-lobbying", "lobbying_filing", importance=99),
        _event(db_session, "accountability-recall", "product_recall", importance=80),
    ]
    db_session.commit()

    result = run_phase6_historical_backfill(
        db_session,
        policy=Phase6BackfillPolicy(total_limit=2, per_type_limit=1, daily_limit=120),
        apply=False,
        as_of=NOW,
        run_id="category-rotation-run",
    )

    assert [item["event_key"] for item in result["events"]] == [
        "phase6-test:money-trade",
        "phase6-test:accountability-recall",
    ]

    for row in rows:
        db_session.delete(row)
    db_session.commit()


def test_phase6_never_releases_an_event_that_was_public_before(db_session):
    row = _event(db_session, "previously-public", "product_recall", importance=100)
    row.published_at = NOW - timedelta(days=1)
    db_session.commit()

    result = run_phase6_historical_backfill(
        db_session,
        policy=Phase6BackfillPolicy(total_limit=1, per_type_limit=1, daily_limit=1),
        apply=True,
        as_of=NOW,
        run_id="previously-public-run",
    )
    db_session.commit()

    assert result["released"] == 0
    assert row.publish_state == "suppressed"
    assert db_session.query(SystemEventBackfillRelease).filter_by(event_key=row.event_key).count() == 0
    db_session.delete(row)
    db_session.commit()

def test_phase6_redundant_schedulers_never_double_publish_within_an_hour(db_session):
    _event(db_session, "hourly-first", "product_recall", importance=100)
    second = _event(db_session, "hourly-second", "sec_filing_batch", importance=99)
    db_session.commit()
    policy = Phase6BackfillPolicy(total_limit=1, per_type_limit=1, daily_limit=24)

    initial = run_phase6_historical_backfill(
        db_session, policy=policy, apply=True, as_of=NOW, run_id="hourly-primary"
    )
    db_session.commit()
    duplicate = run_phase6_historical_backfill(
        db_session,
        policy=policy,
        apply=True,
        as_of=NOW + timedelta(minutes=5),
        run_id="hourly-redundant",
    )
    db_session.commit()
    next_hour = run_phase6_historical_backfill(
        db_session,
        policy=policy,
        apply=False,
        as_of=NOW + timedelta(minutes=60),
        run_id="hourly-next",
    )

    assert initial["released"] == 1
    assert duplicate["released"] == 0
    assert duplicate["cadence_blocked"] is True
    assert duplicate["released_in_cadence_window"] == 1
    assert next_hour["released"] == 1
    assert next_hour["events"][0]["event_key"] == second.event_key

    db_session.query(SystemEventBackfillRelease).filter(
        SystemEventBackfillRelease.event_key.like("phase6-test:hourly-%")
    ).delete(synchronize_session=False)
    db_session.query(SystemEvent).filter(
        SystemEvent.event_key.like("phase6-test:hourly-%")
    ).delete(synchronize_session=False)
    db_session.commit()


def test_scheduler_has_hourly_phase6_release_fallback():
    job = next(item for item in JOB_REGISTRY if item.name == "release_phase6_historical_events")

    assert job.interval_hours == 1
    assert job.script == "jobs/release_phase6_historical_events.py"
    assert job.args == [
        "--apply", "--total-limit", "5", "--per-type-limit", "1",
        "--daily-limit", "120", "--min-importance", "60", "--max-age-days", "730",
    ]

