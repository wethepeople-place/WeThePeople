from datetime import date

import pytest
from fastapi import HTTPException

from models.database import CompanyDonation, TrackedMember
from models.social_models import SystemEvent
from routers.government_feed import _published_system_event_query, _validate_event_id
from services.influence_system_events import backfill_donation_events, build_donation_event_drafts


def _member(person_id: str, bioguide_id: str, name: str) -> TrackedMember:
    return TrackedMember(
        person_id=person_id,
        bioguide_id=bioguide_id,
        display_name=name,
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
    )


def _donation(dedupe_hash: str, person_id: str | None, candidate_name: str, **overrides) -> CompanyDonation:
    values = {
        "entity_type": "defense",
        "entity_id": "example-defense",
        "person_id": person_id,
        "committee_name": "Example Defense PAC",
        "committee_id": "C00999999",
        "candidate_name": candidate_name,
        "candidate_id": f"H9MD{dedupe_hash[:5]}",
        "amount": 5_000.0,
        "cycle": "2026",
        "donation_date": date(2026, 11, 20),
        "source_url": "https://www.fec.gov/data/disbursements/?committee_id=C00999999",
        "dedupe_hash": dedupe_hash,
    }
    values.update(overrides)
    return CompanyDonation(**values)


def test_donation_drafts_group_recipients_and_keep_children_auditable(db_session):
    first = _member("donation-one", "D999991", "First Recipient")
    second = _member("donation-two", "D999992", "Second Recipient")
    rows = [
        _donation("a" * 64, first.person_id, first.display_name),
        _donation(
            "b" * 64,
            second.person_id,
            second.display_name,
            amount=10_000.0,
            donation_date=date(2026, 11, 21),
        ),
        _donation("c" * 64, first.person_id, first.display_name, amount=2_500.0),
        _donation("d" * 64, None, "Unmatched Candidate"),
    ]
    db_session.add_all([first, second, *rows])
    db_session.commit()

    fixture_hashes = {row.dedupe_hash for row in rows}
    drafts = build_donation_event_drafts(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)
    children = {draft.event_key: draft for draft in drafts if draft.event_type == "political_donation"}
    batches = [draft for draft in drafts if draft.event_type == "donation_batch"]

    assert children[f"donation:{'a' * 64}"].suppression_reason == "grouped_donation_batch"
    assert children[f"donation:{'b' * 64}"].suppression_reason == "grouped_donation_batch"
    assert children[f"donation:{'c' * 64}"].suppression_reason == "below_materiality_threshold"
    assert children[f"donation:{'d' * 64}"].suppression_reason == "unmatched_recipient"
    assert len(batches) == 1
    batch = batches[0]
    assert batch.publish_state == "published"
    assert batch.event_key.startswith("donation-batch:")
    assert batch.source_record_id not in fixture_hashes
    assert batch.payload["money_amount"] == 17_500.0
    assert batch.payload["money_recipient_count"] == 2
    assert {row["display_name"] for row in batch.payload["money_recipients"]} == {
        "First Recipient", "Second Recipient",
    }
    first_total = next(
        row["amount"] for row in batch.payload["money_recipients"]
        if row["display_name"] == "First Recipient"
    )
    assert first_total == 7_500.0


def test_donation_batch_is_idempotent_and_money_feed_excludes_children(db_session):
    member = _member("donation-three", "D999993", "Third Recipient")
    donation = _donation("e" * 64, member.person_id, member.display_name, committee_id="C00888888")
    db_session.add_all([member, donation])
    db_session.commit()

    fixture_hashes = {donation.dedupe_hash}
    expected_key = next(
        draft.event_key
        for draft in build_donation_event_drafts(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)
        if draft.event_type == "donation_batch"
    )
    first = backfill_donation_events(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)
    batch = db_session.query(SystemEvent).filter_by(event_key=expected_key).one()
    batch_id = batch.id
    second = backfill_donation_events(db_session, candidate_limit=10, dedupe_hashes=fixture_hashes)

    assert first.published == second.published == 1
    assert db_session.query(SystemEvent).filter_by(event_key=batch.event_key).count() == 1
    assert db_session.query(SystemEvent).filter_by(id=batch_id).one().source_type == "fec_disbursement_batch"
    assert db_session.query(SystemEvent).filter_by(event_key=f"donation:{'e' * 64}").one().publish_state == "suppressed"
    money = _published_system_event_query(db_session, user=None, issue_slug=None, feed_type="money")
    assert money.filter(SystemEvent.event_type == "donation_batch").count() == 1
    assert money.filter(SystemEvent.event_type == "political_donation").count() == 0


def test_aggregate_event_ids_are_valid_for_engagement():
    _validate_event_id(f"donation-batch:{'f' * 64}")
    _validate_event_id("roll-call:119:2:house:412")
    with pytest.raises(HTTPException):
        _validate_event_id("donation-batch:not-stable")
    with pytest.raises(HTTPException):
        _validate_event_id("roll-call:house-412")
