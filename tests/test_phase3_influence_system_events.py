import json
from datetime import date, datetime, timezone

from models.database import CongressionalTrade, TrackedMember
from models.defense_models import DefenseGovernmentContract, TrackedDefenseCompany
from models.finance_models import (
    FinanceEnforcement,
    FinanceGovernmentContract,
    FinanceLobbyingRecord,
    TrackedInstitution,
)
from models.social_models import SystemEvent
from models.transportation_models import (
    TrackedTransportationCompany,
    TransportationGovernmentContract,
)
from routers.government_feed import _published_system_event_query, _validate_event_id
from services.phase3_influence_system_events import _trade_drafts, reconcile_phase3_influence_events


def test_phase3_streams_are_grouped_source_backed_and_idempotent(db_session):
    member = TrackedMember(
        person_id="phase3-member",
        bioguide_id="P300001",
        display_name="Phase Three Member",
        chamber="house",
        state="MD",
        party="I",
        is_active=1,
    )
    bank = TrackedInstitution(
        institution_id="phase3-bank",
        display_name="Phase Three Bank",
        sector_type="bank",
        is_active=1,
    )
    trades = [
        CongressionalTrade(
            person_id=member.person_id,
            ticker=ticker,
            asset_name=f"{ticker} common stock",
            transaction_type="purchase",
            amount_range="$1,001 - $15,000",
            disclosure_date=date(2026, 12, 10),
            transaction_date=date(2026, 12, 1 + index),
            owner="Self",
            source_url=f"https://disclosures-clerk.house.gov/public_disc/ptr-pdfs/2026/{index}.pdf",
            dedupe_hash=character * 64,
        )
        for index, (ticker, character) in enumerate((("AAA", "a"), ("BBB", "b")))
    ]
    lobbying = FinanceLobbyingRecord(
        institution_id=bank.institution_id,
        filing_uuid="11111111-2222-3333-4444-555555555555",
        filing_year=2026,
        filing_period="Q3",
        income=250_000,
        registrant_name="Example Registrant",
        client_name=bank.display_name,
        lobbying_issues="FIN",
        specific_issues="Banking policy",
        dedupe_hash="c" * 64,
    )
    contract = FinanceGovernmentContract(
        institution_id=bank.institution_id,
        award_id="CONT_AWD_PHASE3",
        award_amount=25_000_000,
        awarding_agency="Department of the Treasury",
        description="Financial operations support",
        start_date=date(2026, 11, 15),
        contract_type="Definitive contract",
        dedupe_hash="d" * 64,
    )
    contract_modification = FinanceGovernmentContract(
        institution_id=bank.institution_id,
        award_id="CONT_AWD_PHASE3",
        award_amount=30_000_000,
        awarding_agency="Department of the Treasury",
        description="Financial operations support modification",
        start_date=date(2026, 12, 1),
        contract_type="Definitive contract modification",
        dedupe_hash="f" * 64,
    )
    enforcement = FinanceEnforcement(
        institution_id=bank.institution_id,
        case_title="Consumer protection consent order",
        case_date=date(2026, 11, 20),
        case_url="https://www.consumerfinance.gov/enforcement/actions/example/",
        enforcement_type="Consent order",
        penalty_amount=5_000_000,
        description="Official consumer protection action.",
        source="CFPB",
        dedupe_hash="e" * 64,
    )
    db_session.add_all([member, bank, *trades, lobbying, contract, contract_modification, enforcement])
    db_session.flush()
    batches, _ = _trade_drafts(db_session, candidate_limit=1, public_limit=1,
                               backfill_status="backfilled", as_of=datetime(2026, 12, 13, tzinfo=timezone.utc))
    assert batches[0].payload["influence_record_count"] == 2
    db_session.commit()

    first = reconcile_phase3_influence_events(
        db_session,
        candidate_limit=50,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()
    second = reconcile_phase3_influence_events(
        db_session,
        candidate_limit=50,
        public_limit=1,
        backfill_status="backfilled",
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )

    assert {name: result["published"] for name, result in first.items()} == {
        "trades": 1,
        "lobbying": 1,
        "contracts": 1,
        "enforcement": 1,
    }
    assert all(result["existing"] >= 1 for result in second.values())
    trade_event = db_session.query(SystemEvent).filter_by(event_type="congressional_trade_batch").one()
    assert trade_event.person_id == member.person_id
    assert json.loads(trade_event.payload_json)["influence_record_count"] == 2
    contract_event = db_session.query(SystemEvent).filter_by(event_type="government_contract_award").one()
    contract_payload = json.loads(contract_event.payload_json)
    assert contract_payload["influence_record_count"] == 2
    assert contract_payload["influence_amount"] == 30_000_000
    assert db_session.query(SystemEvent).filter(SystemEvent.event_type.in_((
        "congressional_trade_batch",
        "lobbying_filing",
        "government_contract_award",
        "enforcement_action",
    ))).count() == 4
    money = _published_system_event_query(db_session, user=None, issue_slug=None, feed_type="money")
    assert money.filter(SystemEvent.event_type.in_((
        "congressional_trade_batch",
        "lobbying_filing",
        "government_contract_award",
        "enforcement_action",
    ))).count() == 4


def test_phase3_event_ids_are_valid_for_engagement():
    for prefix in ("trade-batch", "lobbying", "contract", "enforcement"):
        _validate_event_id(f"{prefix}:{'f' * 64}")



def test_contract_awards_are_global_and_future_records_stay_private(db_session):
    defense = TrackedDefenseCompany(
        company_id="phase3-defense",
        display_name="Shared Award Company",
        sector_type="defense",
        is_active=1,
    )
    transportation = TrackedTransportationCompany(
        company_id="phase3-transportation",
        display_name="Shared Award Company",
        sector_type="transportation",
        is_active=1,
    )
    shared_fields = {
        "award_id": "GLOBAL_AWARD_PHASE3",
        "award_amount": 75_000_000,
        "awarding_agency": "Department of the Air Force",
        "description": "Aircraft support",
        "start_date": date(2026, 12, 5),
        "contract_type": "Definitive contract",
    }
    defense_copy = DefenseGovernmentContract(
        company_id=defense.company_id,
        dedupe_hash="1" * 64,
        **shared_fields,
    )
    transportation_copy = TransportationGovernmentContract(
        company_id=transportation.company_id,
        dedupe_hash="2" * 64,
        **shared_fields,
    )
    future = DefenseGovernmentContract(
        company_id=defense.company_id,
        award_id="FUTURE_AWARD_PHASE3",
        award_amount=90_000_000,
        awarding_agency="Department of Defense",
        description="Future-dated support",
        start_date=date(2028, 1, 1),
        contract_type="Definitive contract",
        dedupe_hash="3" * 64,
    )
    db_session.add_all([defense, transportation, defense_copy, transportation_copy, future])
    db_session.commit()

    result = reconcile_phase3_influence_events(
        db_session,
        candidate_limit=50,
        public_limit=2,
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()

    assert result["contracts"]["published"] == 1
    # The session also contains the earlier grouping test's award.
    events = db_session.query(SystemEvent).filter(
        SystemEvent.event_type == "government_contract_award",
        SystemEvent.source_record_id.in_(("GLOBAL_AWARD_PHASE3", "FUTURE_AWARD_PHASE3")),
    ).all()
    assert len(events) == 2
    shared = next(row for row in events if row.source_record_id == "GLOBAL_AWARD_PHASE3")
    future_event = next(row for row in events if row.source_record_id == "FUTURE_AWARD_PHASE3")
    assert shared.publish_state == "published"
    assert json.loads(shared.payload_json)["influence_record_count"] == 1
    assert future_event.publish_state == "suppressed"
    assert future_event.suppression_reason == "future_source_record"

    legacy_duplicate = SystemEvent(
        event_key="contract:legacy-sector-scoped",
        event_type="government_contract_award",
        source_type="usaspending_award",
        source_record_id="GLOBAL_AWARD_PHASE3",
        source_label="USASpending.gov award",
        source_url="https://www.usaspending.gov/",
        publish_state="published",
        backfill_status="live",
        payload_json="{}",
        importance=80,
        occurred_at=datetime(2026, 12, 5, tzinfo=timezone.utc),
    )
    future_event.publish_state = "published"
    future_event.suppression_reason = None
    db_session.add(legacy_duplicate)
    db_session.commit()

    reconcile_phase3_influence_events(
        db_session,
        candidate_limit=50,
        public_limit=2,
        as_of=datetime(2026, 12, 13, tzinfo=timezone.utc),
    )
    db_session.commit()

    assert db_session.query(SystemEvent).filter_by(
        event_type="government_contract_award",
        source_record_id="GLOBAL_AWARD_PHASE3",
    ).count() == 1
    refreshed_future = db_session.query(SystemEvent).filter_by(
        event_type="government_contract_award",
        source_record_id="FUTURE_AWARD_PHASE3",
    ).one()
    assert refreshed_future.publish_state == "suppressed"
    assert refreshed_future.suppression_reason == "future_source_record"
