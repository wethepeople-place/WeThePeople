"""Tests for the current CMS Open Payments connector."""

from connectors import cms_payments as cms


class DummyResponse:
    def __init__(self, *, payload=None):
        self._payload = payload or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_profile_map_contains_verified_affiliates_and_excludes_false_matches():
    assert cms.CMS_COMPANY_PROFILE_IDS["pfizer"][0] == "100000000286"
    assert "100000000329" in cms.CMS_COMPANY_PROFILE_IDS["johnson-johnson"]
    assert "100000000089" in cms.CMS_COMPANY_PROFILE_IDS["roche"]
    assert cms.CMS_COMPANY_PROFILE_IDS["biogen"] == ("100000000193",)
    assert cms.CMS_COMPANY_PROFILE_IDS["endo-pharma"] == ("100001411985",)
    assert "zoetis" not in cms.CMS_COMPANY_PROFILE_IDS


def test_fetch_payments_uses_indexed_profile_id_and_current_distribution(monkeypatch):
    monkeypatch.setattr(cms.time, "sleep", lambda _seconds: None)
    monkeypatch.setitem(
        cms.CMS_COMPANY_PROFILE_IDS,
        "test-company",
        ("100000000286",),
    )
    calls = []

    def fake_post(url, json, headers, timeout):
        calls.append((url, json, headers, timeout))
        return DummyResponse(
            payload={
                "results": [
                    {
                        "record_id": "1230173971",
                        "date_of_payment": "05/12/2025",
                        "total_amount_of_payment_usdollars": "2000.00",
                        "nature_of_payment_or_transfer_of_value": "Charitable Contribution",
                        "teaching_hospital_name": "Beth Israel Deaconess Medical Center",
                        "recipient_state": "MA",
                    }
                ]
            }
        )

    monkeypatch.setattr(cms.requests, "post", fake_post)
    payments = cms.fetch_payments("test-company", limit=3)

    assert len(calls) == 1
    url, payload, _headers, timeout = calls[0]
    assert url == f"{cms.CMS_QUERY_BASE}/{cms.DISTRIBUTION_ID}"
    assert timeout == 60
    assert payload["conditions"] == [
        {
            "resource": "t",
            "property": "applicable_manufacturer_or_applicable_gpo_making_payment_id",
            "value": "100000000286",
            "operator": "=",
        }
    ]
    assert payments == [
        {
            "record_id": "1230173971",
            "payment_date": "2025-05-12",
            "amount": 2000.0,
            "payment_nature": "Charitable Contribution",
            "physician_name": "Beth Israel Deaconess Medical Center",
            "physician_specialty": None,
            "state": "MA",
            "dedupe_hash": cms._compute_hash("1230173971"),
        }
    ]


def test_fetch_payments_balances_profiles_and_returns_newest(monkeypatch):
    monkeypatch.setitem(
        cms.CMS_COMPANY_PROFILE_IDS,
        "multi-company",
        ("1001", "1002"),
    )
    requested = []

    def fake_fetch(profile_id, limit):
        requested.append((profile_id, limit))
        dates = {"1001": "2025-01-01", "1002": "2025-12-31"}
        return [
            {
                "record_id": profile_id,
                "payment_date": dates[profile_id],
                "dedupe_hash": cms._compute_hash(profile_id),
            }
        ]

    monkeypatch.setattr(cms, "_fetch_profile_payments", fake_fetch)
    payments = cms.fetch_payments("multi-company", limit=3)

    assert requested == [("1001", 2), ("1002", 2)]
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


def test_normalise_payment_date_accepts_cms_format():
    assert cms._normalise_payment_date("12/31/2025") == "2025-12-31"
    assert cms._normalise_payment_date("") is None
