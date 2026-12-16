from datetime import date, datetime, timezone

from connectors import regulationsgov
from connectors.regulationsgov import ApiResult, ApiResultStatus
from jobs.detect_anomalies import detect_late_trade_disclosures
from jobs.scheduler import JOB_REGISTRY
from models.database import Anomaly, CongressionalTrade, TrackedMember
from models.social_models import SystemEvent
from routers.government_feed import _published_system_event_query
from services.phase5_remaining_system_events import reconcile_phase5_remaining_events


def test_regulatory_comments_require_verified_organization(monkeypatch):
    def fake_get(path, params, api_key):
        if path == "/comments":
            return ApiResult(
                status=ApiResultStatus.SUCCESS,
                data={
                    "data": [{"id": "COMMENT-1"}, {"id": "COMMENT-2"}],
                    "meta": {"totalPages": 1},
                },
            )
        details = {
            "/comments/COMMENT-1": {
                "organization": "Acme Corporation",
                "title": "Safety reporting rule",
                "postedDate": "2026-12-01",
                "agencyId": "EPA",
                "docketId": "EPA-2026-1",
                "documentId": "EPA-2026-1-0001",
                "comment": "Acme's public comment.",
            },
            "/comments/COMMENT-2": {
                "organization": "Unrelated Organization",
                "title": "Safety reporting rule",
                "postedDate": "2026-12-01",
                "agencyId": "EPA",
            },
        }
        return ApiResult(
            status=ApiResultStatus.SUCCESS,
            data={"data": {"id": path.rsplit("/", 1)[-1], "attributes": details[path]}},
        )

    monkeypatch.setattr(regulationsgov, "_api_get", fake_get)

    rows = regulationsgov.fetch_comments_by_org("Acme Corp.", api_key="test-key")

    assert len(rows) == 1
    assert rows[0]["comment_id"] == "COMMENT-1"
    assert rows[0]["commenter_name"] == "Acme Corporation"
    assert rows[0]["comment_text"] == "Acme's public comment."


def test_builtin_anomaly_detection_publishes_source_backed_event(db_session, monkeypatch):
    member = TrackedMember(
        person_id="system-post-anomaly-member",
        bioguide_id="Z900001",
        display_name="System Post Test Member",
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
    )
    trade = CongressionalTrade(
        person_id=member.person_id,
        ticker="TEST",
        asset_name="Test Company",
        transaction_type="purchase",
        amount_range="$1,001 - $15,000",
        transaction_date=date(2026, 9, 1),
        disclosure_date=date(2026, 11, 15),
        source_url="https://disclosures-clerk.house.gov/",
        reporting_gap="75 Days",
        dedupe_hash="system-post-source-trade",
    )
    db_session.add_all([member, trade])
    db_session.commit()

    first = detect_late_trade_disclosures(
        db_session,
        as_of=datetime(2026, 12, 16, tzinfo=timezone.utc),
    )
    second = detect_late_trade_disclosures(
        db_session,
        as_of=datetime(2026, 12, 16, tzinfo=timezone.utc),
    )

    assert first["inserted"] == 1
    assert second["existing"] == 1
    anomaly = db_session.query(Anomaly).filter_by(entity_id=member.person_id).one()
    assert anomaly.score >= 7
    assert "does not establish" in anomaly.description

    monkeypatch.setattr(
        "services.phase5_remaining_system_events.find_closed_loops",
        lambda *args, **kwargs: {"closed_loops": [], "stats": {}},
    )
    reconcile_phase5_remaining_events(
        db_session,
        candidate_limit=500,
        public_limit=500,
        as_of=datetime(2026, 12, 16, tzinfo=timezone.utc),
    )
    event = db_session.query(SystemEvent).filter(
        SystemEvent.event_type == "anomaly_detected",
        SystemEvent.person_id == member.person_id,
    ).one()
    assert event.publish_state == "published"
    assert event.source_url == "https://disclosures-clerk.house.gov/"
    anomaly_feed = _published_system_event_query(
        db_session,
        user=None,
        issue_slug=None,
        feed_type="accountability.anomalies",
    )
    donation_feed = _published_system_event_query(
        db_session,
        user=None,
        issue_slug=None,
        feed_type="money.donations",
    )
    assert anomaly_feed.filter(SystemEvent.id == event.id).count() == 1
    assert donation_feed.filter(SystemEvent.id == event.id).count() == 0

    db_session.delete(event)
    db_session.delete(anomaly)
    db_session.delete(trade)
    db_session.delete(member)
    db_session.commit()


def test_regulatory_comment_scheduler_is_bounded_and_daily():
    job = next(item for item in JOB_REGISTRY if item.name == "sync_regulatory_comments")

    assert job.interval_hours == 24
    assert job.args == ["--limit", "25"]
