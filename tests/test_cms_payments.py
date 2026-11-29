"""Tests for the current CMS Open Payments connector."""

from connectors import cms_payments as cms


class DummyResponse:
    def __init__(self, *, text="", payload=None):
        self.text = text
        self._payload = payload or {}

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_discover_company_profiles_prioritises_exact_us_match(monkeypatch):
    html = """
    <table><tbody>
      <tr><td><a href="/company/1002">PFIZER CANADA INC</a></td><td>Canada</td></tr>
      <tr><td><a href="/company/1001">PFIZER INC.</a></td><td>New York<br>United States</td></tr>
      <tr><td><a href="/company/1003">PFIZER INTERNATIONAL LLC</a></td><td>New York<br>United States</td></tr>
    </tbody></table>
    """
    monkeypatch.setattr(cms.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(
        cms.requests,
        "get",
        lambda *args, **kwargs: DummyResponse(text=html),
    )

    profiles = cms.discover_company_profiles("PFIZER", max_profiles=3)

    assert [profile["profile_id"] for profile in profiles] == [
        "1001",
        "1003",
        "1002",
    ]


def test_fetch_payments_uses_indexed_profile_id_and_current_distribution(monkeypatch):
    monkeypatch.setattr(cms.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(
        cms,
        "discover_company_profiles",
        lambda *_args, **_kwargs: [
            {"profile_id": "100000000286", "name": "PFIZER INC.", "location": "United States"}
        ],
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

    payments = cms.fetch_payments("PFIZER", limit=3, max_profiles=1)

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


def test_normalise_payment_date_accepts_cms_format():
    assert cms._normalise_payment_date("12/31/2025") == "2025-12-31"
    assert cms._normalise_payment_date("") is None
