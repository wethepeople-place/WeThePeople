from datetime import date

from jobs.sync_donations import current_fec_cycle


def test_current_fec_cycle_uses_even_year_period():
    assert current_fec_cycle(date(2026, 11, 16)) == "2026"
    assert current_fec_cycle(date(2027, 1, 1)) == "2028"


def test_fec_request_errors_never_log_api_key(monkeypatch, caplog):
    import logging

    import requests

    from jobs import sync_donations

    exposed_key = "replacement-fec-key-must-never-appear"
    response = requests.Response()
    response.status_code = 422
    response.url = (
        "https://api.open.fec.gov/v1/schedules/schedule_b/"
        f"?committee_id=C00000000&api_key={exposed_key}"
    )
    error = requests.exceptions.HTTPError(
        f"422 Client Error for url: {response.url}",
        response=response,
    )

    monkeypatch.setattr(sync_donations, "FEC_API_KEY", exposed_key)
    monkeypatch.setattr(sync_donations, "FEC_REQUEST_DELAY_SECONDS", 0)
    monkeypatch.setattr(
        sync_donations.requests,
        "get",
        lambda *args, **kwargs: (_ for _ in ()).throw(error),
    )

    with caplog.at_level(logging.ERROR, logger="sync_donations"):
        assert sync_donations.fec_get("schedules/schedule_b/", {}) is None

    assert exposed_key not in caplog.text
    assert "api_key=" not in caplog.text
    assert "HTTPError (HTTP 422)" in caplog.text
