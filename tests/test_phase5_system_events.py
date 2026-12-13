from datetime import date, datetime, timezone
import json

from models.database import TrackedMember
from models.finance_models import TrackedInstitution
from models.health_models import FDARecall, TrackedCompany
from models.social_models import SystemEvent
from models.transportation_models import NHTSARecall, TrackedTransportationCompany
from routers.government_feed import _published_system_event_query, _validate_event_id
from services.phase5_system_events import (
    reconcile_phase5_recall_events,
    reconcile_phase5_sanction_events,
)


def test_recall_reconciliation_is_durable_density_limited_and_idempotent(db_session):
    health = TrackedCompany(
        company_id="phase5-health",
        display_name="Phase Five Health",
        sector_type="pharma",
        is_active=1,
    )
    transport = TrackedTransportationCompany(
        company_id="phase5-transport",
        display_name="Phase Five Motors",
        sector_type="automotive",
        is_active=1,
    )
    fda_material = FDARecall(
        company_id=health.company_id,
        recall_number="F-1000-2026",
        classification="Class I",
        recall_initiation_date=date(2026, 12, 10),
        product_description="Example medicine",
        reason_for_recall="Potential contamination",
        status="Ongoing",
        dedupe_hash="a" * 64,
    )
    fda_low_value = FDARecall(
        company_id=health.company_id,
        recall_number="F-1001-2026",
        classification="Class III",
        recall_initiation_date=date(2026, 12, 9),
        product_description="Example packaging",
        reason_for_recall="Label formatting",
        status="Ongoing",
        dedupe_hash="b" * 64,
    )
    nhtsa = NHTSARecall(
        company_id=transport.company_id,
        recall_number="26V999000",
        make="Phase",
        model="Five",
        model_year=2026,
        recall_date="2026-12-11",
        component="AIR BAGS",
        summary="Air bag may not deploy.",
        consequence="Increased injury risk.",
        remedy="Dealers will replace the part.",
        dedupe_hash="c" * 64,
    )
    db_session.add_all([health, transport, fda_material, fda_low_value, nhtsa])
    db_session.commit()

    first = reconcile_phase5_recall_events(db_session, candidate_limit=20, public_limit=1, backfill_status="backfilled")
    db_session.commit()
    second = reconcile_phase5_recall_events(db_session, candidate_limit=20, public_limit=1, backfill_status="backfilled")

    assert first["published"] == 1
    assert first["suppressed"] == 2
    assert second["existing"] == 3
    assert db_session.query(SystemEvent).filter_by(event_type="product_recall").count() == 3
    assert db_session.query(SystemEvent).filter_by(event_key=f"recall:fda:{'b' * 64}").one().suppression_reason == "below_materiality_threshold"
    assert db_session.query(SystemEvent).filter_by(event_key=f"recall:fda:{'a' * 64}").one().suppression_reason == "batch_density_limit"
    published = db_session.query(SystemEvent).filter_by(event_key=f"recall:nhtsa:{'c' * 64}").one()
    assert published.publish_state == "published"
    assert "Phase Five Motors" in published.payload_json
    accountability = _published_system_event_query(db_session, user=None, issue_slug=None, feed_type="accountability")
    assert accountability.filter(SystemEvent.event_type == "product_recall").count() == 1


def test_recall_event_ids_are_valid_for_engagement():
    _validate_event_id(f"recall:fda:{'d' * 64}")
    _validate_event_id(f"recall:nhtsa:{'e' * 64}")


def test_sanctions_reconciliation_requires_source_detail_and_is_density_limited(db_session):
    member = TrackedMember(
        person_id="phase5-member",
        bioguide_id="P500001",
        display_name="Phase Five Member",
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
        sanctions_status="sdn",
        sanctions_data=json.dumps({
            "ent_num": "12345",
            "sdn_name": "PHASE FIVE MEMBER",
            "sdn_type": "individual",
            "program": "GLOMAG",
        }),
        sanctions_checked_at=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    institution = TrackedInstitution(
        institution_id="phase5-bank",
        display_name="Phase Five Bank",
        sector_type="bank",
        is_active=1,
        sanctions_status="multi",
        sanctions_data=json.dumps({
            "opensanctions_id": "ofac-67890",
            "datasets": "US OFAC SDN; EU CFSP",
            "sanctions": "US and EU programs",
        }),
        sanctions_checked_at=datetime(2026, 12, 12, tzinfo=timezone.utc),
    )
    unsupported = TrackedInstitution(
        institution_id="phase5-pep",
        display_name="Phase Five PEP",
        sector_type="bank",
        is_active=1,
        sanctions_status="pep",
        sanctions_checked_at=datetime(2026, 12, 11, tzinfo=timezone.utc),
    )
    db_session.add_all([member, institution, unsupported])
    db_session.commit()

    first = reconcile_phase5_sanction_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()
    second = reconcile_phase5_sanction_events(
        db_session,
        candidate_limit=20,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )

    assert first == {"published": 1, "suppressed": 2, "existing": 0, "scanned": 3}
    assert second["existing"] == 3
    events = db_session.query(SystemEvent).filter_by(event_type="sanctions_match").all()
    assert len(events) == 3
    published = next(event for event in events if event.publish_state == "published")
    assert published.person_id == member.person_id
    assert published.source_url.endswith("Details.aspx?id=12345")
    assert "does not independently establish wrongdoing" in published.payload_json
    assert {event.suppression_reason for event in events if event.publish_state == "suppressed"} == {
        "batch_density_limit",
        "not_a_sanctions_designation",
    }
    accountability = _published_system_event_query(
        db_session, user=None, issue_slug=None, feed_type="accountability"
    )
    assert accountability.filter(SystemEvent.event_type == "sanctions_match").count() == 1


def test_sanction_event_ids_are_valid_for_engagement():
    _validate_event_id(f"sanction:politics:phase5-member:{'f' * 64}")

