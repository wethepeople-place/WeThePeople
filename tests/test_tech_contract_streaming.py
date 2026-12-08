from jobs import sync_tech_data as sync_job
from models.tech_models import GovernmentContract, TrackedTechCompany
from utils.company_source_identities import USASpendingIdentity


def _award(award_id: str, amount: float, dedupe_hash: str) -> dict:
    return {
        "award_id": award_id,
        "award_amount": amount,
        "awarding_agency": "Test Agency",
        "description": "Bounded contract window test",
        "start_date": "2026-01-01",
        "end_date": "2026-12-31",
        "contract_type": "Definitive Contract",
        "dedupe_hash": dedupe_hash,
    }


def test_contract_backfill_commits_each_bounded_window(db_session, monkeypatch):
    company = db_session.query(TrackedTechCompany).filter_by(
        company_id="test-tech"
    ).one()
    company.usaspending_recipient_name = "TEST TECH"
    db_session.query(GovernmentContract).filter_by(
        company_id=company.company_id
    ).delete()
    db_session.commit()

    monkeypatch.setattr(
        sync_job,
        "get_tech_usaspending_identity",
        lambda *args, **kwargs: USASpendingIdentity(
            search_text="TEST TECH",
            allowed_recipient_patterns=("TEST TECH",),
            backfill_start_fiscal_year=2010,
        ),
    )
    monkeypatch.setattr(sync_job, "_current_fiscal_year", lambda: 2011)
    monkeypatch.setattr(
        sync_job,
        "_fiscal_year_months",
        lambda fiscal_year: [
            (f"{fiscal_year}-01-01", f"{fiscal_year}-12-31")
        ],
    )

    fetched_periods = []

    def fake_fetch(identity, start_date, end_date):
        fetched_periods.append((start_date, end_date))
        if start_date.startswith("2010"):
            return [_award("TEST123_P00001", 100.0, "window-hash-1")]
        return [
            _award("TEST123_P00002", 150.0, "window-hash-2"),
            _award("OTHER456_P00001", 50.0, "window-hash-3"),
        ]

    monkeypatch.setattr(sync_job, "_fetch_contract_period", fake_fetch)

    original_commit = db_session.commit
    commits = []

    def counting_commit():
        commits.append(True)
        original_commit()

    monkeypatch.setattr(db_session, "commit", counting_commit)

    inserted = sync_job.sync_government_contracts(company, db_session)

    assert inserted == 2
    assert fetched_periods == [
        ("2010-01-01", "2010-12-31"),
        ("2011-01-01", "2011-12-31"),
    ]
    assert len(commits) == 2

    rows = (
        db_session.query(GovernmentContract)
        .filter_by(company_id=company.company_id)
        .order_by(GovernmentContract.award_id)
        .all()
    )
    assert len(rows) == 2
    by_parent = {
        sync_job._contract_parent_key(row.award_id): row for row in rows
    }
    assert by_parent["TEST123"].award_id == "TEST123_P00002"
    assert by_parent["TEST123"].award_amount == 150.0
    assert by_parent["OTHER456"].award_amount == 50.0
