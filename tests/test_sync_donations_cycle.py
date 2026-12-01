from datetime import date

import pytest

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
        with pytest.raises(sync_donations.FECRequestError):
            sync_donations.fec_get("schedules/schedule_b/", {})

    assert exposed_key not in caplog.text
    assert "api_key=" not in caplog.text
    assert "HTTPError (HTTP 422)" in caplog.text


def test_schedule_b_replays_complete_compound_cursor(monkeypatch):
    from jobs import sync_donations

    calls = []
    responses = iter([
        {
            "results": [{"sub_id": "1"}, {"sub_id": "2"}],
            "pagination": {
                "last_indexes": {
                    "last_index": "222",
                    "last_disbursement_amount": 125000.0,
                }
            },
        },
        {
            "results": [{"sub_id": "3"}],
            "pagination": {"last_indexes": {}},
        },
    ])

    def fake_fec_get(endpoint, params):
        calls.append((endpoint, dict(params)))
        return next(responses)

    monkeypatch.setattr(sync_donations, "fec_get", fake_fec_get)
    monkeypatch.setattr(sync_donations.time, "sleep", lambda *_: None)

    pages = list(sync_donations.iter_committee_disbursement_pages(
        "C00000000",
        "2026",
        per_page=2,
        max_results=10,
    ))

    assert [[item["sub_id"] for item in page] for page in pages] == [
        ["1", "2"],
        ["3"],
    ]
    assert calls[1][1]["last_index"] == "222"
    assert calls[1][1]["last_disbursement_amount"] == 125000.0


def test_schedule_b_iterator_fetches_only_one_page_at_a_time(monkeypatch):
    from jobs import sync_donations

    calls = []

    def fake_fec_get(endpoint, params):
        calls.append(dict(params))
        page_number = len(calls)
        return {
            "results": [
                {"sub_id": f"{page_number}-1"},
                {"sub_id": f"{page_number}-2"},
            ],
            "pagination": {
                "last_indexes": {
                    "last_index": str(page_number),
                    "last_disbursement_amount": 1000 - page_number,
                }
            },
        }

    monkeypatch.setattr(sync_donations, "fec_get", fake_fec_get)
    monkeypatch.setattr(sync_donations.time, "sleep", lambda *_: None)

    pages = sync_donations.iter_committee_disbursement_pages(
        "C00000000",
        "2026",
        per_page=2,
        max_results=3,
    )

    assert [item["sub_id"] for item in next(pages)] == ["1-1", "1-2"]
    assert len(calls) == 1
    assert [item["sub_id"] for item in next(pages)] == ["2-1"]
    assert len(calls) == 2
    with pytest.raises(StopIteration):
        next(pages)


def test_schedule_b_rejects_repeated_cursor(monkeypatch):
    from jobs import sync_donations

    def fake_fec_get(endpoint, params):
        return {
            "results": [{"sub_id": "1"}, {"sub_id": "2"}],
            "pagination": {
                "last_indexes": {
                    "last_index": "same",
                    "last_disbursement_amount": 50.0,
                }
            },
        }

    monkeypatch.setattr(sync_donations, "fec_get", fake_fec_get)
    monkeypatch.setattr(sync_donations.time, "sleep", lambda *_: None)

    pages = sync_donations.iter_committee_disbursement_pages(
        "C00000000",
        "2026",
        per_page=2,
        max_results=10,
    )
    next(pages)
    next(pages)

    with pytest.raises(sync_donations.FECRequestError) as error:
        next(pages)

    assert "PaginationCursorError" in str(error.value)
    assert "api_key=" not in str(error.value)


def test_page_dedupe_reserves_hashes_when_session_autoflush_is_disabled():
    from jobs import sync_donations

    class FakeQuery:
        def filter_by(self, **kwargs):
            return self

        def first(self):
            return None

    class FakeSession:
        def __init__(self):
            self.query_calls = 0

        def query(self, model):
            self.query_calls += 1
            return FakeQuery()

    session = FakeSession()
    staged_hashes = set()

    assert not sync_donations._donation_exists_or_reserve(
        session,
        "same-fec-row",
        staged_hashes,
    )
    assert sync_donations._donation_exists_or_reserve(
        session,
        "same-fec-row",
        staged_hashes,
    )
    assert session.query_calls == 1


def test_pac_search_variants_add_safe_t_rowe_price_fallbacks():
    from jobs import sync_donations

    variants = sync_donations._pac_search_variants("T. Rowe Price Group Inc.")

    assert variants[0] == "T. ROWE PRICE"
    assert "T ROWE PRICE" in variants
    assert "ROWE PRICE" in variants
    assert "T" not in variants
    assert "T." not in variants


def test_committee_search_422_falls_through_to_safe_variant(monkeypatch):
    from jobs import sync_donations

    calls = []

    def fake_search(variant):
        calls.append(variant)
        if variant == "T. ROWE PRICE":
            raise sync_donations.FECRequestError(
                "committees/",
                status=422,
                error_type="HTTPError",
            )
        return []

    monkeypatch.setattr(sync_donations, "search_committees", fake_search)
    monkeypatch.setattr(sync_donations.time, "sleep", lambda *_: None)

    committees, tried = sync_donations.search_committee_variants(
        "T. Rowe Price Group Inc.",
        "t-rowe-price",
    )

    assert committees == []
    assert tried[:2] == ["T. ROWE PRICE", "T ROWE PRICE"]
    assert calls[:2] == tried[:2]


def test_committee_search_fails_when_every_variant_is_rejected(monkeypatch):
    from jobs import sync_donations

    def reject_every_variant(_variant):
        raise sync_donations.FECRequestError(
            "committees/",
            status=422,
            error_type="HTTPError",
        )

    monkeypatch.setattr(sync_donations, "search_committees", reject_every_variant)

    with pytest.raises(sync_donations.FECRequestError) as error:
        sync_donations.search_committee_variants(
            "T. Rowe Price Group Inc.",
            "t-rowe-price",
        )

    assert error.value.error_type == "AllSearchVariantsRejected"
    assert error.value.status == 422


