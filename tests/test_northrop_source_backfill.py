import zipfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from connectors.usaspending import USASpendingResultCapError, fetch_contracts

from jobs.backfill_tech_patents import (
    collect_company_patent_ids,
    collect_companies_patent_ids,
    iter_matching_patents,
    resolve_bulk_files,
)
from jobs.audit_tech_sources import source_status
from jobs.sync_tech_data import (
    _contract_parent_key,
    _fetch_contract_period,
    _current_fiscal_year,
    _fiscal_year_months,
    sync_all,
)
from utils.company_source_identities import (
    TECH_USASPENDING_IDENTITIES,
    TECH_USPTO_ASSIGNEE_PATTERNS,
    get_tech_usaspending_identity,
    get_tech_uspto_assignee_patterns,
)


def _write_zip(path, member, contents):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, contents)


def test_northrop_source_identity_explicitly_includes_current_legal_names():
    spending = get_tech_usaspending_identity("northrop-grumman", "NORTHROP GRUMMAN CORPORATION")
    assert spending.search_text == "NORTHROP GRUMMAN"
    assert spending.allowed_recipient_patterns == ("NORTHROP GRUMMAN",)
    assert spending.backfill_start_fiscal_year == 2015
    assert get_tech_uspto_assignee_patterns("northrop-grumman") == ("NORTHROP GRUMMAN",)


def test_audited_defense_contract_identities_are_fiscal_year_sliced():
    expected = {
        "anduril",
        "bae-systems",
        "booz-allen",
        "general-dynamics",
        "l3harris",
        "leidos",
        "lockheed-martin",
        "northrop-grumman",
        "raytheon",
        "saic",
    }

    assert expected <= TECH_USASPENDING_IDENTITIES.keys()
    for company_id in expected:
        identity = TECH_USASPENDING_IDENTITIES[company_id]
        assert identity.backfill_start_fiscal_year == 2015
        assert identity.allowed_recipient_patterns


def test_audited_defense_patent_identities_use_distinctive_legal_prefixes():
    expected = {
        "anduril": ("ANDURIL INDUSTRIES",),
        "bae-systems": ("BAE SYSTEMS",),
        "booz-allen": ("BOOZ ALLEN HAMILTON",),
        "general-dynamics": ("GENERAL DYNAMICS",),
        "l3harris": ("L3HARRIS TECHNOLOGIES",),
        "leidos": ("LEIDOS",),
        "lockheed-martin": ("LOCKHEED MARTIN",),
        "northrop-grumman": ("NORTHROP GRUMMAN",),
        "raytheon": ("RAYTHEON",),
        "saic": ("SCIENCE APPLICATIONS INTERNATIONAL",),
    }

    actual = {company_id: TECH_USPTO_ASSIGNEE_PATTERNS[company_id] for company_id in expected}
    assert actual == expected


def test_contract_parent_key_and_federal_fiscal_year():
    assert _contract_parent_key("HQ014711C0006_P00012") == "HQ014711C0006"
    assert _contract_parent_key("HQ014711C0006") == "HQ014711C0006"
    assert _current_fiscal_year(date(2026, 9, 30)) == 2026
    assert _current_fiscal_year(date(2026, 10, 1)) == 2027
    periods = _fiscal_year_months(2026)
    assert len(periods) == 12
    assert periods[0] == ("2025-10-01", "2025-10-31")
    assert periods[4] == ("2026-02-01", "2026-02-28")
    assert periods[-1] == ("2026-09-01", "2026-09-30")


def test_contract_sync_accepts_bounded_date_window(monkeypatch):
    company = SimpleNamespace(
        company_id="northrop-grumman",
        display_name="Northrop Grumman Corporation",
        usaspending_recipient_name="NORTHROP GRUMMAN CORPORATION",
    )
    calls = []

    class Query:
        def filter_by(self, **_kwargs):
            return self

        def all(self):
            return []

        def first(self):
            return None

    class Database:
        def query(self, *_args):
            return Query()

        def add(self, _record):
            raise AssertionError("dry run must not write")

    def fake_fetch(_identity, start_date, end_date):
        calls.append((start_date, end_date))
        return []

    monkeypatch.setattr("jobs.sync_tech_data._fetch_contract_period", fake_fetch)
    from jobs.sync_tech_data import sync_government_contracts

    sync_government_contracts(
        company,
        Database(),
        dry_run=True,
        contract_start_date="2026-11-01",
        contract_end_date="2026-11-07",
    )

    assert calls == [("2026-11-01", "2026-11-07")]


def test_contract_sync_rejects_partial_or_reversed_window():
    from jobs.sync_tech_data import sync_government_contracts

    company = SimpleNamespace(
        company_id="northrop-grumman",
        display_name="Northrop Grumman Corporation",
        usaspending_recipient_name="NORTHROP GRUMMAN CORPORATION",
    )

    class Query:
        def filter_by(self, **_kwargs):
            return self

        def all(self):
            return []

    class Database:
        def query(self, *_args):
            return Query()

    with pytest.raises(ValueError, match="provided together"):
        sync_government_contracts(company, Database(), dry_run=True, contract_start_date="2026-11-01")

    with pytest.raises(ValueError, match="must not be after"):
        sync_government_contracts(
            company,
            Database(),
            dry_run=True,
            contract_start_date="2026-11-08",
            contract_end_date="2026-11-07",
        )


def test_guarded_contract_fetch_fails_instead_of_returning_a_capped_result(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "results": [
                    {
                        "Award ID": "TEST-1",
                        "Award Amount": 1,
                        "Recipient Name": "TEST COMPANY",
                    }
                ]
            }

    monkeypatch.setattr("connectors.usaspending.time.sleep", lambda _seconds: None)
    monkeypatch.setattr("connectors.usaspending.requests.post", lambda *args, **kwargs: Response())

    with pytest.raises(USASpendingResultCapError):
        fetch_contracts(
            "TEST COMPANY",
            limit=1,
            max_pages=1,
            fail_on_page_cap=True,
        )


def test_capped_contract_period_is_split_without_losing_dates(monkeypatch):
    calls = []

    def fake_fetch(_name, *, start_date, end_date, **_kwargs):
        calls.append((start_date, end_date))
        if (start_date, end_date) == ("2026-01-01", "2026-01-31"):
            raise USASpendingResultCapError("capped")
        return [{"award_id": start_date, "dedupe_hash": start_date}]

    monkeypatch.setattr("jobs.sync_tech_data.fetch_contracts", fake_fetch)
    identity = SimpleNamespace(search_text="TEST", allowed_recipient_patterns=())

    rows = _fetch_contract_period(identity, "2026-01-01", "2026-01-31")

    assert calls == [
        ("2026-01-01", "2026-01-31"),
        ("2026-01-01", "2026-01-16"),
        ("2026-01-17", "2026-01-31"),
    ]
    assert [row["award_id"] for row in rows] == ["2026-01-01", "2026-01-17"]


def test_guarded_sync_propagates_company_failures(monkeypatch):
    company = SimpleNamespace(
        company_id="northrop-grumman",
        display_name="Northrop Grumman Corporation",
    )

    class Query:
        def filter(self, *_args, **_kwargs):
            return self

        def all(self):
            return [company]

    class Database:
        def query(self, *_args, **_kwargs):
            return Query()

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr("jobs.sync_tech_data.SessionLocal", Database)
    monkeypatch.setattr(
        "jobs.sync_tech_data.sync_government_contracts",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(USASpendingResultCapError("capped")),
    )

    with pytest.raises(RuntimeError, match="northrop-grumman"):
        sync_all(
            company_id="northrop-grumman",
            skip_sec=True,
            skip_patents=True,
            skip_stocks=True,
            skip_lobbying=True,
            skip_ftc=True,
            dry_run=True,
            fail_on_error=True,
        )


def test_patent_bulk_parser_matches_northrop_family_and_rejects_other_companies(tmp_path):
    assignees = tmp_path / "g_assignee_disambiguated.tsv.zip"
    patents = tmp_path / "g_patent.tsv.zip"
    _write_zip(
        assignees,
        "g_assignee_disambiguated.tsv",
        "patent_id\tdisambig_assignee_organization\n"
        "1001\tNorthrop Grumman Systems Corporation\n"
        "1002\tUnrelated Northrop Supply LLC\n"
        "1003\tNorthrop Grumman Innovation Systems, Inc.\n",
    )
    _write_zip(
        patents,
        "g_patent.tsv",
        "patent_id\tpatent_title\tpatent_date\tpatent_abstract\tnum_claims\n"
        "1001\tRadar signal processor\t2026-01-02\tSignal processing system\t18\n"
        "1002\tUnrelated fastener\t2026-01-03\tFastener\t4\n"
        "1003\tAutonomous flight control\t2026-02-03\tFlight control system\t22\n",
    )

    ids, scanned = collect_company_patent_ids(assignees, ("NORTHROP GRUMMAN",))
    assert scanned == 3
    assert ids == {"1001", "1003"}

    rows = list(iter_matching_patents(patents, ids))
    assert [row["patent_number"] for row in rows] == ["1001", "1003"]
    assert rows[0]["num_claims"] == 18


def test_patent_bulk_parser_scans_a_company_batch_once(tmp_path):
    assignees = tmp_path / "g_assignee_disambiguated.tsv.zip"
    _write_zip(
        assignees,
        "g_assignee_disambiguated.tsv",
        "patent_id\tdisambig_assignee_organization\n"
        "1001\tNorthrop Grumman Systems Corporation\n"
        "2001\tMicrosoft Technology Licensing, LLC\n"
        "3001\tUnrelated Company\n",
    )
    matched, scanned = collect_companies_patent_ids(
        assignees,
        {
            "northrop-grumman": ("NORTHROP GRUMMAN",),
            "microsoft": ("MICROSOFT TECHNOLOGY LICENSING",),
        },
    )
    assert scanned == 3
    assert matched == {
        "northrop-grumman": {"1001"},
        "microsoft": {"2001"},
    }


def test_patent_batch_normalizes_each_assignee_row_once(monkeypatch, tmp_path):
    import jobs.backfill_tech_patents as patent_job

    assignees = tmp_path / "g_assignee_disambiguated.tsv.zip"
    _write_zip(
        assignees,
        "g_assignee_disambiguated.tsv",
        "patent_id\tdisambig_assignee_organization\n"
        "1001\tNorthrop Grumman Systems Corporation\n"
        "2001\tLockheed Martin Corporation\n"
        "3001\tUnrelated Company\n",
    )
    original = patent_job._normalize_org
    calls = []

    def counted(value):
        calls.append(value)
        return original(value)

    monkeypatch.setattr(patent_job, "_normalize_org", counted)
    patent_job.collect_companies_patent_ids(
        assignees,
        {
            "northrop-grumman": ("NORTHROP GRUMMAN",),
            "lockheed-martin": ("LOCKHEED MARTIN",),
        },
    )

    # Two configured patterns plus exactly one normalization per archive row.
    assert len(calls) == 5


def test_patent_bulk_files_use_public_fallback_without_odp_key(monkeypatch, tmp_path):
    monkeypatch.setattr("jobs.backfill_tech_patents.list_files_for_product", lambda _product: [])

    assignees, patents = resolve_bulk_files(tmp_path, download=False)

    assert assignees == tmp_path / "g_assignee_disambiguated.tsv.zip"
    assert patents == tmp_path / "g_patent.tsv.zip"


def test_workflow_filters_structured_logs_from_company_id_lists():
    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github"
        / "workflows"
        / "backfill-tech-sources.yml"
    ).read_text(encoding="utf-8")

    assert workflow.count("| grep -E '^[a-z0-9-]+$'") == 2


def test_source_status_distinguishes_pending_from_real_zero():
    assert source_status(2, True) == "available"
    assert source_status(0, True) == "pending_backfill"
    assert source_status(0, False) == "not_configured"

