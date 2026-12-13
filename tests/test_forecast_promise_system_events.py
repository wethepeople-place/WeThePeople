import json
from datetime import datetime, timedelta, timezone

from models.civic_models import Milestone, Promise
from models.forecast_models import ExternalForecastMarket, ForecastMarket
from models.social_models import SystemEvent
from services.forecast_promise_system_events import (
    publish_external_forecast_movement,
    publish_forecast_opened,
    publish_forecast_resolved,
    publish_promise_evidence,
    publish_promise_group,
    publish_promise_status_changed,
    reconcile_phase4_events,
)


NOW = datetime(2026, 12, 13, 1, 0, tzinfo=timezone.utc)


def test_forecast_open_and_resolution_publish_distinct_durable_events(db_session):
    market = ForecastMarket(
        market_type="community",
        subject_id="phase4-test-forecast",
        question="Will the Phase 4 acceptance test pass?",
        options_json=[{"key": "yes", "label": "Yes"}, {"key": "no", "label": "No"}],
        status="open",
        closes_at=NOW + timedelta(days=30),
        resolves_at=NOW + timedelta(days=60),
        source_url="https://example.gov/phase4",
        topic_slug="economy",
        resolution_criteria="Resolves Yes when the published acceptance report records a passing result.",
        reviewed_at=NOW,
        created_at=NOW,
    )
    db_session.add(market)
    db_session.flush()

    publish_forecast_opened(db_session, market)
    publish_forecast_opened(db_session, market)
    market.status = "resolved"
    market.resolved_option = "yes"
    market.resolution_source_url = "https://example.gov/phase4/result"
    market.resolution_reason = "The official acceptance report recorded a passing result."
    market.resolved_at = NOW + timedelta(days=10)
    publish_forecast_resolved(db_session, market)
    db_session.commit()

    rows = db_session.query(SystemEvent).filter(SystemEvent.source_url.like("https://example.gov/phase4%")).all()
    assert {row.event_type for row in rows} == {"forecast_opened", "forecast_resolved"}
    assert len(rows) == 2
    result = next(row for row in rows if row.event_type == "forecast_resolved")
    assert json.loads(result.payload_json)["forecast_resolved_option"] == "Yes"


def test_external_forecast_requires_ten_point_movement(db_session):
    market = ExternalForecastMarket(
        provider="polymarket",
        provider_market_id="phase4-movement-test",
        question="Will the material movement test pass?",
        outcomes_json=["Yes", "No"],
        implied_probabilities_json=[0.62, 0.38],
        volume="10000",
        liquidity="5000",
        closes_at=NOW + timedelta(days=30),
        source_url="https://polymarket.com/event/phase4-movement-test",
        category="economy",
        quality_status="published",
        quality_score=100,
        quality_reasons_json=[],
        last_observed_at=NOW,
    )
    db_session.add(market)
    db_session.flush()

    assert publish_external_forecast_movement(db_session, market, [0.60, 0.40], [0.62, 0.38], observed_at=NOW) is False
    assert publish_external_forecast_movement(db_session, market, [0.50, 0.50], [0.62, 0.38], observed_at=NOW) is True
    db_session.commit()

    row = db_session.query(SystemEvent).filter_by(event_type="forecast_movement").filter(
        SystemEvent.source_url == market.source_url,
    ).one()
    payload = json.loads(row.payload_json)
    assert payload["forecast_options"][0]["change"] == 0.12
    assert "12 percentage points" in payload["headline"]


def test_promises_group_by_representative_and_publish_evidence_and_status(db_session):
    promises = [
        Promise(
            person_id="test-senator",
            person_name="Test Senator",
            title=f"Phase 4 test promise {index}",
            description="A documented public commitment.",
            source_url=f"https://example.gov/promise-{index}",
            promise_date=NOW - timedelta(days=index),
            category="economy",
            status="pending",
            created_at=NOW + timedelta(minutes=index),
        )
        for index in range(1, 5)
    ]
    db_session.add_all(promises)
    db_session.flush()

    publish_promise_group(db_session, promises[0])
    group = db_session.query(SystemEvent).filter_by(event_type="promise_created").filter(
        SystemEvent.person_id == "test-senator",
    ).one()
    assert len(json.loads(group.payload_json)["promise_items"]) == 4

    milestone = Milestone(
        promise_id=promises[0].id,
        title="Official implementation report",
        description="The agency published a measurable implementation update.",
        evidence_url="https://example.gov/promise-1/evidence",
        created_at=NOW + timedelta(hours=1),
    )
    db_session.add(milestone)
    db_session.flush()
    publish_promise_evidence(db_session, promises[0], milestone)

    promises[0].status = "in_progress"
    publish_promise_status_changed(db_session, promises[0], "pending", occurred_at=NOW + timedelta(hours=2))
    db_session.commit()

    assert db_session.query(SystemEvent).filter_by(event_type="promise_evidence_added").filter(
        SystemEvent.person_id == "test-senator",
    ).count() == 1
    status = db_session.query(SystemEvent).filter_by(event_type="promise_status_changed").filter(
        SystemEvent.person_id == "test-senator",
    ).one()
    assert json.loads(status.payload_json)["promise_status"] == "in_progress"


def test_reconciler_limits_new_promise_groups_without_losing_audit_rows(db_session):
    rows = [
        Promise(
            person_id="phase4-density-person",
            person_name="Density Test Person",
            title=f"Density promise {index}",
            source_url=f"https://example.gov/density-{index}",
            category="economy",
            status="pending",
            created_at=datetime(2030, 1, index, tzinfo=timezone.utc),
        )
        for index in range(1, 4)
    ]
    db_session.add_all(rows)
    db_session.flush()

    reconcile_phase4_events(db_session, candidate_limit=1000, public_limit=1, backfill_status="backfilled")
    db_session.commit()

    events = db_session.query(SystemEvent).filter(
        SystemEvent.event_type == "promise_created",
        SystemEvent.person_id == "phase4-density-person",
    ).all()
    assert len(events) == 3
    assert sum(row.publish_state == "published" for row in events) == 1
    assert sum(row.publish_state == "suppressed" for row in events) == 2
    assert {row.suppression_reason for row in events if row.publish_state == "suppressed"} == {"batch_density_limit"}
