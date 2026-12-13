from datetime import date, datetime, timezone

from models.court_models import CourtCase, CourtEvent
from models.database import SourceDocument
from models.finance_models import CFPBComplaint, SECInsiderTrade, TrackedInstitution
from models.health_models import FDAAdverseEvent, TrackedCompany
from models.social_models import SystemEvent
from routers.government_feed import GovernmentFeedEvent, _system_event_payload, _validate_event_id
from services.phase7_public_signal_events import (
    reconcile_consumer_complaint_events,
    reconcile_court_events,
    reconcile_health_safety_events,
    reconcile_insider_trade_events,
)


NOW = datetime(2026, 12, 13, tzinfo=timezone.utc)


def test_insider_trade_is_grouped_sourced_capped_and_idempotent(db_session):
    institution = TrackedInstitution(
        institution_id="phase7-bank", display_name="Phase Seven Bank", sector_type="bank", is_active=1,
    )
    db_session.add(institution)
    for index, value in enumerate((75_000, 80_000), 1):
        db_session.add(SECInsiderTrade(
            institution_id=institution.institution_id,
            filer_name="Example Executive",
            filer_title="Director",
            transaction_date=date(2026, 12, 12),
            transaction_type="S",
            total_value=value,
            filing_url="https://www.sec.gov/Archives/example",
            dedupe_hash=f"trade-{index}",
        ))
    db_session.commit()

    first = reconcile_insider_trade_events(db_session, public_limit=1, as_of=NOW)
    db_session.commit()
    second = reconcile_insider_trade_events(db_session, public_limit=1, as_of=NOW)

    assert first == {"published": 1, "suppressed": 0, "existing": 0, "scanned": 1}
    assert second["existing"] == 1
    event = db_session.query(SystemEvent).filter_by(event_type="major_insider_trade").one()
    assert event.source_url.startswith("https://www.sec.gov/")
    assert "does not by itself indicate improper trading" in event.payload_json


def test_health_alert_requires_a_serious_cluster(db_session):
    company = TrackedCompany(
        company_id="phase7-health", display_name="Phase Seven Health", sector_type="pharma", is_active=1,
    )
    db_session.add(company)
    for index in range(3):
        db_session.add(FDAAdverseEvent(
            company_id=company.company_id,
            report_id=f"safety-{index}",
            receive_date=date(2026, 12, 12),
            serious=1,
            drug_name="Example Medicine",
            reaction="Example reaction",
            dedupe_hash=f"safety-hash-{index}",
        ))
    db_session.commit()

    result = reconcile_health_safety_events(db_session, public_limit=1, as_of=NOW)

    assert result["published"] == 1
    event = db_session.query(SystemEvent).filter_by(event_type="health_safety_alert").one()
    assert "do not prove" in event.payload_json
    assert '"report_count":3' in event.payload_json


def test_complaint_spike_uses_recent_baseline_and_never_exposes_narratives(db_session):
    institution = TrackedInstitution(
        institution_id="phase7-cfpb", display_name="Phase Seven Credit", sector_type="bank", is_active=1,
    )
    db_session.add(institution)
    for index in range(10):
        db_session.add(CFPBComplaint(
            institution_id=institution.institution_id,
            complaint_id=f"recent-{index}",
            date_received=date(2026, 12, 12),
            product="Credit card",
            issue="Billing dispute",
            complaint_narrative="private consumer text must never be copied",
        ))
    for index in range(2):
        db_session.add(CFPBComplaint(
            institution_id=institution.institution_id,
            complaint_id=f"baseline-{index}",
            date_received=date(2026, 11, 20),
            product="Credit card",
            issue="Billing dispute",
        ))
    db_session.commit()

    result = reconcile_consumer_complaint_events(db_session, public_limit=1, as_of=NOW)

    assert result["published"] == 1
    event = db_session.query(SystemEvent).filter_by(event_type="consumer_complaint_spike").one()
    assert "private consumer text" not in event.payload_json
    assert "not verified findings" in event.payload_json
    assert _system_event_payload(event)["issue"] == {
        "slug": "economy",
        "title": "Economy",
    }


def test_court_feed_only_publishes_substantive_cited_events(db_session):
    source = SourceDocument(
        url="https://www.courtlistener.com/example",
        publisher="U.S. District Court",
        retrieved_at=NOW,
        content_hash="phase7-court-source",
    )
    db_session.add(source)
    db_session.flush()
    source_id = source.id
    case = CourtCase(
        case_id="phase7-case",
        case_name="Example v. Example",
        court_name="U.S. District Court",
        jurisdiction="federal",
        docket_number="1:26-cv-00001",
        filed_date=date(2026, 1, 1),
        procedural_status="decided",
        docket_url="https://pacer.uscourts.gov/example",
        source_id=source_id,
        last_verified_at=NOW,
    )
    decision = CourtEvent(
        case_id=case.case_id,
        event_date=date(2026, 12, 12),
        event_type="decision",
        assertion_kind="decision",
        summary="The court entered a decision.",
        document_url="https://www.courtlistener.com/example",
        source_id=source_id,
    )
    db_session.add_all([case, decision])
    db_session.commit()

    result = reconcile_court_events(db_session, public_limit=1, as_of=NOW)

    assert result["published"] == 1
    event = db_session.query(SystemEvent).filter_by(event_type="major_court_event").one()
    assert event.source_url == "https://www.courtlistener.com/example"
    assert "does not add findings beyond it" in event.payload_json



def test_phase7_events_are_valid_public_feed_types_and_engagement_ids():
    event_keys = {
        "major_insider_trade": f"insider-trade:{'a' * 64}",
        "health_safety_alert": f"health-alert:{'b' * 64}",
        "consumer_complaint_spike": f"complaint-spike:{'c' * 64}",
        "major_court_event": f"court-event:{'d' * 64}",
    }
    for event_type, event_id in event_keys.items():
        _validate_event_id(event_id)
        item = GovernmentFeedEvent(
            id=event_id,
            event_type=event_type,
            label="Official update",
            headline="Source-backed headline",
            summary="Source-backed summary",
            occurred_at="2026-12-13T00:00:00+00:00",
            importance=80,
            source_label="Official source",
            source_url="https://example.gov/record",
        )
        assert item.event_type == event_type
