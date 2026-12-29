"""Tests for the multi-year CMS Open Payments connector."""

import pytest

from connectors import cms_payments as cms


class DummyResponse:
    def __init__(self, *, payload=None):
        self._payload = payload or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def _row(record_id: str, payment_date: str):
    return {
        "record_id": record_id,
        "date_of_payment": payment_date,
        "total_amount_of_payment_usdollars": "2000.00",
        "nature_of_payment_or_transfer_of_value": "Charitable Contribution",
        "teaching_hospital_name": "Beth Israel Deaconess Medical Center",
        "recipient_state": "MA",
    }


def test_profile_map_contains_verified_affiliates_and_excludes_false_matches():
    assert cms.CMS_COMPANY_PROFILE_IDS["pfizer"][0] == "100000000286"
    assert "100000000329" in cms.CMS_COMPANY_PROFILE_IDS["johnson-johnson"]
    assert "100000000089" in cms.CMS_COMPANY_PROFILE_IDS["roche"]
    assert cms.CMS_COMPANY_PROFILE_IDS["biogen"] == ("100000000193",)
    assert cms.CMS_COMPANY_PROFILE_IDS["endo-pharma"] == ("100001411985",)
    assert "zoetis" not in cms.CMS_COMPANY_PROFILE_IDS
    assert cms.CMS_COMPANY_PROFILE_IDS["merck"] == ("100000000053",)


def test_fetch_payments_queries_each_requested_year_by_profile_id(monkeypatch):
    monkeypatch.setattr(cms.time, "sleep", lambda _seconds: None)
    monkeypatch.setitem(
        cms.CMS_COMPANY_PROFILE_IDS,
        "test-company",
        ("100000000286",),
    )
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append((url, json, headers, timeout))
        year = 2025 if cms.GENERAL_PAYMENT_DATASETS[2025] in url else 2024
        return DummyResponse(payload={"results": [_row(str(year), f"05/12/{year}")]})

    monkeypatch.setattr(cms.requests, "post", fake_post)
    payments = cms.fetch_payments(
        "test-company",
        limit_per_year=3,
        program_years=(2025, 2024),
    )

    assert len(calls) == 2
    assert calls[0][0] == (
        f"{cms.CMS_QUERY_BASE}/{cms.GENERAL_PAYMENT_DATASETS[2025]}/0"
    )
    assert calls[1][0] == (
        f"{cms.CMS_QUERY_BASE}/{cms.GENERAL_PAYMENT_DATASETS[2024]}/0"
    )
    assert calls[0][1]["conditions"][0]["value"] == "100000000286"
    assert {payment["record_id"] for payment in payments} == {"2024", "2025"}


def test_fetch_payments_balances_profiles_and_returns_newest(monkeypatch):
    monkeypatch.setitem(
        cms.CMS_COMPANY_PROFILE_IDS,
        "multi-company",
        ("1001", "1002"),
    )
    requested = []

    def fake_fetch(profile_id, program_year, limit):
        requested.append((profile_id, program_year, limit))
        dates = {"1001": "2025-01-01", "1002": "2025-12-31"}
        return [{
            "record_id": profile_id,
            "payment_date": dates[profile_id],
            "dedupe_hash": cms._compute_hash(profile_id),
        }]

    monkeypatch.setattr(cms, "_fetch_profile_payments", fake_fetch)
    payments = cms.fetch_payments(
        "multi-company",
        limit_per_year=3,
        program_years=(2025,),
    )

    assert requested == [("1001", 2025, 2), ("1002", 2025, 2)]
    assert [payment["record_id"] for payment in payments] == ["1002", "1001"]


def test_fetch_payments_skips_unmapped_company(monkeypatch):
    monkeypatch.setattr(
        cms,
        "_fetch_profile_payments",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("unmapped company must not call CMS")
        ),
    )
    assert cms.fetch_payments("no-such-company") == []


def test_rejects_unknown_program_year():
    with pytest.raises(ValueError):
        cms.fetch_payments("johnson-johnson", program_years=(2018,))


def test_source_failure_raises_instead_of_returning_partial_data(monkeypatch):
    monkeypatch.setattr(cms.time, "sleep", lambda _seconds: None)
    monkeypatch.setitem(cms.CMS_COMPANY_PROFILE_IDS, "test-company", ("1001",))

    def fail(*_args, **_kwargs):
        raise TimeoutError("upstream timeout")

    monkeypatch.setattr(cms.requests, "post", fail)
    with pytest.raises(RuntimeError):
        cms.fetch_payments("test-company", program_years=(2025,))


def test_normalise_payment_date_accepts_cms_format():
    assert cms._normalise_payment_date("12/31/2025") == "2025-12-31"
    assert cms._normalise_payment_date("") is None
