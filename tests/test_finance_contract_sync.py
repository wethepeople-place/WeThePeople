"""Regression tests for finance USASpending subject and award deduplication."""

from jobs import sync_finance_political_data as sync_job
from models.finance_models import FinanceGovernmentContract, TrackedInstitution


def _award(award_id: str, amount: float) -> dict:
    return {
        "award_id": award_id,
        "award_amount": amount,
        "awarding_agency": "Test Agency",
        "description": "Verified banking services award",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "contract_type": "Definitive Contract",
        "recipient_name": "Test Bank Corp",
    }


def test_finance_contract_sync_keeps_one_parent_award(db_session, monkeypatch):
    inst = db_session.query(TrackedInstitution).filter_by(institution_id="test-bank").one()

    monkeypatch.setattr(
        sync_job,
        "fetch_usaspending_contracts",
        lambda *args, **kwargs: [
            _award("TEST123_P00001", 100.0),
            _award("TEST123_P00002", 150.0),
        ],
    )
    sync_job.fetch_contracts(db_session, inst)

    rows = db_session.query(FinanceGovernmentContract).filter_by(
        institution_id="test-bank"
    ).all()
    assert len(rows) == 1
    assert rows[0].award_id == "TEST123_P00002"
    assert rows[0].award_amount == 150.0

    monkeypatch.setattr(
        sync_job,
        "fetch_usaspending_contracts",
        lambda *args, **kwargs: [_award("TEST123_P00003", 175.0)],
    )
    sync_job.fetch_contracts(db_session, inst)

    rows = db_session.query(FinanceGovernmentContract).filter_by(
        institution_id="test-bank"
    ).all()
    assert len(rows) == 1
    assert rows[0].award_id == "TEST123_P00003"
    assert rows[0].award_amount == 175.0

