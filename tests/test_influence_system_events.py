from datetime import date

import pytest
from fastapi import HTTPException

from models.database import CompanyDonation, TrackedMember
from models.social_models import SystemEvent
from routers.government_feed import _published_system_event_query, _validate_event_id
from services.influence_system_events import backfill_donation_events, build_donation_event_drafts


def _member(person_id: str = "donation-recipient", bioguide_id: str = "D999999") -> TrackedMember:
    return TrackedMember(
        person_id=person_id,
        bioguide_id=bioguide_id,
        display_name="Donation Recipient",
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
    )


def _donation(dedupe_hash: str, **overrides) -> CompanyDonation:
    values = {
        "entity_type": "defense",
        "entity_id": "example-defense",
        "person_id": "donation-recipient",
        "committee_name": "Example Defense PAC",
        "committee_id": "C00999999",
        "candidate_name": "Donation Recipient",
        "candidate_id": "H9MD99999",
        "amount": 5_000.0,
        "cycle": "2026",
        "donation_date": date(2026, 11, 20),
        "source_url": "https://www.fec.gov/data/disbursements/?committee_id=C00999999",
        "dedupe_hash": dedupe_hash,
    }
    values.update(overrides)
    return CompanyDonation(**values)


def test_donation_drafts_use_upstream_identity_and_auditable_suppression(db_session):
    member = _member()
    publishable = _donation("a" * 64)
    below_threshold = _donation("b" * 64, amount=2_500.0)
    unmatched = _donation("c" * 64, person_id=None, candidate_name="Unmatched Candidate")
    db_session.add_all([member, publishable, below_threshold, unmatched])
    db_session.commit()

    fixture_hashes = {"a" * 64, "b" * 64, "c" * 64}
    drafts = build_donation_event_drafts(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)
    by_key = {draft.event_key: draft for draft in drafts}

    published = by_key[f"donation:{'a' * 64}"]
    assert published.publish_state == "published"
    assert published.source_record_id == "a" * 64
    assert published.source_record_id != str(publishable.id)
    assert published.event_type == "political_donation"
    assert published.issue_slug == "wars"
    assert published.payload["money_amount"] == 5_000.0
    assert published.payload["money_entity_name"] == "Example Defense PAC"
    assert "does not by itself prove influence" in published.payload["summary"]

    assert by_key[f"donation:{'b' * 64}"].suppression_reason == "below_materiality_threshold"
    assert by_key[f"donation:{'c' * 64}"].suppression_reason == "unmatched_recipient"


def test_donation_backfill_is_idempotent_and_money_filter_isolated(db_session):
    second_member = _member("donation-recipient-two", "D999998")
    second_donation = _donation(
        "d" * 64,
        amount=25_000.0,
        person_id=second_member.person_id,
        candidate_name=second_member.display_name,
    )
    db_session.add_all([second_member, second_donation])
    db_session.commit()

    fixture_hashes = {"d" * 64}
    first = backfill_donation_events(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)
    event = db_session.query(SystemEvent).filter_by(event_key=f"donation:{'d' * 64}").one()
    event_id = event.id
    second = backfill_donation_events(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)

    assert first.published == second.published == 1
    assert db_session.query(SystemEvent).filter_by(event_key=f"donation:{'d' * 64}").count() == 1
    assert db_session.query(SystemEvent).filter_by(id=event_id).one().source_record_id == "d" * 64
    assert _published_system_event_query(
        db_session, user=None, issue_slug=None, feed_type="money"
    ).filter(SystemEvent.event_key == f"donation:{'d' * 64}").count() == 1
    assert _published_system_event_query(
        db_session, user=None, issue_slug=None, feed_type="legislation"
    ).filter(SystemEvent.event_key == f"donation:{'d' * 64}").count() == 0


def test_donation_event_ids_are_valid_for_engagement():
    _validate_event_id(f"donation:{'e' * 64}")
    with pytest.raises(HTTPException):
        _validate_event_id("donation:not-a-stable-fec-hash")

