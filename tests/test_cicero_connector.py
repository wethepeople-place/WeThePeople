import logging

import requests

from connectors import cicero


def test_normalizes_only_state_and_local_officials():
    payload = {
        "response": {
            "errors": [],
            "results": {
                "officials": [
                    {
                        "sk": 10,
                        "first_name": "Alex",
                        "last_name": "Rivera",
                        "party": "Nonpartisan",
                        "title": "Mayor",
                        "web_form_url": "https://example.gov/contact",
                        "email_addresses": ["mayor@example.gov"],
                        "office": {
                            "title": "Mayor",
                            "district": {"district_type": "LOCAL_EXEC", "label": "Example City", "state": "MD"},
                            "chamber": {"url": "https://example.gov", "is_appointed": False},
                        },
                    },
                    {
                        "sk": 11,
                        "first_name": "Federal",
                        "last_name": "Official",
                        "office": {"district": {"district_type": "NATIONAL_LOWER"}},
                    },
                ]
            },
        }
    }

    officials = cicero.normalize_officials(payload)

    assert len(officials) == 1
    assert officials[0]["display_name"] == "Alex Rivera"
    assert officials[0]["group"] == "county_city"
    assert officials[0]["contacts"]["email"] == "mayor@example.gov"


def test_request_failure_does_not_log_address_or_key(monkeypatch, caplog):
    private_street = "123 Private Home Road"
    private_key = "secret-cicero-key"
    monkeypatch.setenv("WTP_CICERO_LOOKUP_ENABLED", "1")
    monkeypatch.setenv("CICERO_API_KEY", private_key)

    def fail_request(*_args, **_kwargs):
        raise requests.RequestException(f"failed for {private_street}?key={private_key}")

    monkeypatch.setattr(cicero.requests, "get", fail_request)
    with caplog.at_level(logging.ERROR):
        try:
            cicero.lookup_officials(street=private_street, city="Example", state="MD", zip_code="21136")
        except cicero.CiceroUnavailableError:
            pass

    assert private_street not in caplog.text
    assert private_key not in caplog.text
    assert "RequestException" in caplog.text

def test_normalizes_real_abbreviated_official_shape_with_top_level_district():
    payload = {
        "response": {
            "errors": [],
            "results": {
                "officials": [
                    {
                        "sk": 12,
                        "first_name": "Jordan",
                        "last_name": "Lee",
                        "party": "Independent",
                        "title": "State Senator",
                        "state": "MD",
                        "district": {
                            "district_id": "30",
                            "district_type__name_short": "STATE_UPPER",
                            "label": "District 30",
                        },
                        "office": {
                            "title": "State Senator",
                            "chamber": {
                                "url": "https://example.gov/senate",
                                "is_appointed": False,
                            },
                        },
                    }
                ]
            },
        }
    }

    officials = cicero.normalize_officials(payload)

    assert len(officials) == 1
    assert officials[0]["display_name"] == "Jordan Lee"
    assert officials[0]["group"] == "state_legislature"
    assert officials[0]["district"]["type"] == "STATE_UPPER"
    assert officials[0]["district"]["id"] == "30"
    assert officials[0]["district"]["state"] == "MD"

def test_normalizes_officials_from_geocoded_candidate_envelope():
    payload = {
        "response": {
            "errors": [],
            "results": {
                "candidates": [
                    {
                        "score": 100,
                        "officials": [
                            {
                                "sk": 13,
                                "first_name": "Casey",
                                "last_name": "Morgan",
                                "title": "County Executive",
                                "district": {
                                    "district_id": "anne-arundel",
                                    "district_type__name_short": "LOCAL_EXEC",
                                    "label": "Anne Arundel County",
                                },
                                "office": {"title": "County Executive"},
                            }
                        ],
                    }
                ]
            },
        }
    }

    officials = cicero.normalize_officials(payload)

    assert len(officials) == 1
    assert officials[0]["display_name"] == "Casey Morgan"
    assert officials[0]["group"] == "county_city"
    assert officials[0]["district"]["type"] == "LOCAL_EXEC"


def test_preserves_county_judicial_and_special_district_officials():
    payload = {
        "response": {
            "errors": [],
            "results": {
                "officials": [
                    {
                        "sk": 21,
                        "first_name": "County",
                        "last_name": "Official",
                        "title": "County Council Member",
                        "district_type": "COUNTY",
                        "district_id": "baltimore",
                        "district_label": "Baltimore County",
                        "state": "MD",
                    },
                    {
                        "sk": 22,
                        "first_name": "Justice",
                        "last_name": "Official",
                        "title": "Circuit Court Judge",
                        "district": {
                            "district_type__name_short": "JUDICIAL",
                            "label": "Third Judicial Circuit",
                        },
                        "state": "MD",
                    },
                    {
                        "sk": 23,
                        "first_name": "Special",
                        "last_name": "Official",
                        "title": "Soil Conservation Supervisor",
                        "district_type": "CONSERVATION",
                        "district_name": "County Conservation District",
                        "state": "MD",
                    },
                ]
            },
        }
    }

    officials = cicero.normalize_officials(payload)

    assert [official["group"] for official in officials] == ["county_city", "judicial", "other"]
    assert officials[0]["district"]["id"] == "baltimore"
    assert officials[0]["district"]["label"] == "Baltimore County"
    assert officials[2]["district"]["label"] == "County Conservation District"


def test_lookup_requests_all_official_types_in_one_credit(monkeypatch):
    monkeypatch.setenv("WTP_CICERO_LOOKUP_ENABLED", "1")
    monkeypatch.setenv("CICERO_API_KEY", "test-key")
    captured = {}

    class Response:
        status_code = 200

        def raise_for_status(self):
            return None

        def json(self):
            return {"response": {"errors": [], "results": {"officials": []}}}

    def fake_get(url, params, timeout):
        captured.update({"url": url, "params": params, "timeout": timeout})
        return Response()

    monkeypatch.setattr(cicero.requests, "get", fake_get)

    assert cicero.lookup_officials(
        street="123 Main Street", city="Reisterstown", state="MD", zip_code="21136"
    ) == []
    assert "district_type" not in captured["params"]
    assert captured["params"]["max"] == "200"


def test_rejects_nonempty_provider_data_when_no_supported_official_can_be_normalized():
    payload = {
        "response": {
            "errors": [],
            "results": {
                "officials": [
                    {
                        "sk": 14,
                        "first_name": "Federal",
                        "last_name": "Only",
                        "district": {"district_type__name_short": "NATIONAL_LOWER"},
                    }
                ]
            },
        }
    }

    try:
        cicero.normalize_officials(payload)
    except cicero.CiceroUnavailableError:
        pass
    else:
        raise AssertionError("unsupported nonempty Cicero data must not be cached as a successful empty lookup")

