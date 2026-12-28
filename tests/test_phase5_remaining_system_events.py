import json
from datetime import date, datetime, timezone

from models.database import Anomaly, TrackedMember
from models.government_data_models import RegulatoryComment
from models.social_models import SystemEvent
from models.state_models import StateBill
from routers.government_feed import _published_system_event_query, _validate_event_id
from services.phase5_remaining_system_events import reconcile_phase5_remaining_events


def test_remaining_phase5_streams_are_source_backed_and_idempotent(db_session, monkeypatch):
    member = TrackedMember(
        person_id="phase5-remaining-member", bioguide_id="P500002", display_name="Phase Five Member",
        chamber="house", state="MD", party="I", is_active=1,
    )
    comment = RegulatoryComment(
        company_id="phase5-company", comment_id="COMMENT-123", document_id="DOC-123",
        docket_id="EPA-2026-0001", agency_id="EPA", title="Clean air reporting rule",
        posted_date=date(2026, 12, 1), commenter_name="Phase Five Company",
        comment_text="Public comment on emissions reporting requirements.", dedupe_hash="a" * 64,
    )
    state_bill = StateBill(
        bill_id="md-2026-HB123", state="MD", legislative_session="2026", identifier="HB 123",
        title="Public school technology safeguards", subjects='["Education", "Technology"]',
        latest_action="Passed House", latest_action_date=date(2026, 12, 2),
        sponsor_name="Example Delegate", source_url="https://openstates.org/md/bills/2026/HB123/",
        dedupe_hash="b" * 64,
    )
    anomaly = Anomaly(
        pattern_type="trade_near_vote", entity_type="person", entity_id=member.person_id,
        entity_name=member.display_name, score=8.5, title="Trade disclosure near related vote",
        description="A disclosed trade occurred near a related recorded vote.",
        evidence=json.dumps([{"title": "Disclosure", "source_url": "https://disclosures-clerk.house.gov/"}]),
        detected_at=datetime(2026, 12, 3, tzinfo=timezone.utc), dedupe_hash="c" * 64,
    )
    db_session.add_all([member, comment, state_bill, anomaly])
    db_session.commit()

    monkeypatch.setattr(
        "services.phase5_remaining_system_events.find_closed_loops",
        lambda *args, **kwargs: {"closed_loops": [{
            "company": {"entity_type": "finance", "entity_id": "phase5-bank", "display_name": "Phase Five Bank"},
            "lobbying": {"total_income": 500_000, "issue_codes": "FIN", "filing_count": 2},
            "bill": {"bill_id": "hr500", "title": "Financial safeguards", "policy_area": "Finance", "status_bucket": "introduced"},
            "committee": {"thomas_id": "HSBA", "name": "Financial Services", "chamber": "House"},
            "politician": {"person_id": member.person_id, "display_name": member.display_name, "committee_role": "Member"},
            "donation": {"total_amount": 25_000, "donation_count": 3, "latest_date": "2026-11-30"},
        }], "stats": {}},
    )

    first = reconcile_phase5_remaining_events(
        db_session, candidate_limit=50, public_limit=1,
        backfill_status="backfilled", as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()
    second = reconcile_phase5_remaining_events(
        db_session, candidate_limit=50, public_limit=1,
        backfill_status="backfilled", as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )

    assert {name: result["published"] for name, result in first.items()} == {
        "regulatory_comments": 1, "state_bills": 1, "anomalies": 1, "closed_loops": 1,
    }
    assert all(result["existing"] == 1 for result in second.values())
    event_types = {"regulatory_comment", "state_bill_update", "anomaly_detected", "closed_influence_loop"}
    assert event_types <= {row.event_type for row in db_session.query(SystemEvent).all()}
    assert db_session.query(SystemEvent).filter_by(event_type="closed_influence_loop").one().person_id == member.person_id
    accountability = _published_system_event_query(db_session, user=None, issue_slug=None, feed_type="accountability")
    assert accountability.filter(SystemEvent.event_type.in_(event_types)).count() >= 4


def test_remaining_phase5_event_ids_are_valid_for_engagement():
    for prefix in ("reg-comment", "state-bill", "anomaly", "closed-loop"):
        _validate_event_id(f"{prefix}:{'f' * 64}")

