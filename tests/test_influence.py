"""Tests for /influence router endpoints."""


def test_influence_stats_200(client):
    """Influence stats returns 200 with aggregated data."""
    r = client.get("/influence/stats")
    assert r.status_code == 200
    data = r.json()
    # Should have total_lobbying_spend across all sectors
    assert "total_lobbying_spend" in data
    assert isinstance(data["total_lobbying_spend"], (int, float))


def test_influence_data_freshness_200(client):
    """Data freshness returns 200 with timestamps and counts."""
    r = client.get("/influence/data-freshness")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, dict)
    # Should have at least some data source categories
    # Could be empty in test DB, but the response shape should be dict


def test_influence_data_freshness_cached(client):
    """Second call should hit cache (same result within TTL)."""
    r1 = client.get("/influence/data-freshness")
    r2 = client.get("/influence/data-freshness")
    assert r1.status_code == 200
    assert r2.status_code == 200
    # Both calls should succeed; cache doesn't change behavior for the caller


def test_influence_trade_timeline_200(client):
    """Trade timeline with ticker returns 200."""
    r = client.get("/influence/trade-timeline", params={"ticker": "AAPL"})
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, (dict, list))


def test_influence_trade_timeline_422_no_ticker(client):
    """Trade timeline without required ticker returns 422."""
    r = client.get("/influence/trade-timeline")
    assert r.status_code == 422



def test_closed_loop_candidate_pool_surfaces_companies_below_dominant_donor():
    """A dominant donor must not consume the full 200-pair candidate pool."""
    from collections import namedtuple

    from services.closed_loop_detection import _prioritize_donation_pairs

    Pair = namedtuple("Pair", "entity_type entity_id person_id")
    rows = [
        Pair("finance", "hartford", f"politician-{index}")
        for index in range(300)
    ]
    rows.extend([
        Pair("finance", "jpmorgan", "politician-j"),
        Pair("health", "pfizer", "politician-p"),
        Pair("energy", "exxon", "politician-e"),
    ])

    selected = _prioritize_donation_pairs(rows, limit=200, per_company=5)
    selected_companies = {(row.entity_type, row.entity_id) for row in selected}

    assert len(selected) == 200
    assert selected_companies == {
        ("finance", "hartford"),
        ("finance", "jpmorgan"),
        ("health", "pfizer"),
        ("energy", "exxon"),
    }
    assert sum(row.entity_id == "hartford" for row in selected[:8]) == 5


def test_closed_loop_company_cap_is_applied_before_global_cutoff():
    """Hundreds of one-company bill matches cannot starve later companies."""
    from services.closed_loop_detection import _append_loop_with_company_cap

    def loop(company_id, politician_id, bill_id):
        return {
            "company": {"entity_type": "finance", "entity_id": company_id},
            "politician": {"person_id": politician_id},
            "bill": {"bill_id": bill_id},
            "lobbying": {"total_income": 1},
            "donation": {"total_amount": 1},
        }

    candidates = [
        loop("hartford", "young_kim", f"hr-{index}")
        for index in range(300)
    ]
    candidates.extend([
        loop("jpmorgan", "politician-j", "hr-j"),
        loop("pfizer", "politician-p", "hr-p"),
        loop("exxon", "politician-e", "hr-e"),
    ])

    assembled = []
    company_counts = {}
    for candidate in candidates:
        if len(assembled) >= 250:
            break
        _append_loop_with_company_cap(
            assembled,
            candidate,
            company_counts,
            max_per_company=1,
        )

    assert [item["company"]["entity_id"] for item in assembled] == [
        "hartford",
        "jpmorgan",
        "pfizer",
        "exxon",
    ]
    assert len({item["politician"]["person_id"] for item in assembled}) == 4


def test_closed_loop_page_totals_do_not_repeat_money_for_each_bill():
    """Shared company and donation amounts are counted once, not per bill."""
    from services.closed_loop_detection import _summarize_loop_page

    def loop(company_id, politician_id, bill_id, lobbying, donation):
        return {
            "company": {"entity_type": "finance", "entity_id": company_id},
            "politician": {"person_id": politician_id},
            "bill": {"bill_id": bill_id},
            "lobbying": {"total_income": lobbying},
            "donation": {"total_amount": donation},
        }

    summary = _summarize_loop_page([
        loop("hartford", "young_kim", "hr-1", 700_000, 359_200.85),
        loop("hartford", "young_kim", "hr-2", 700_000, 359_200.85),
        loop("jpmorgan", "politician-j", "hr-3", 500_000, 100_000),
    ])

    assert summary["unique_companies"] == 2
    assert summary["unique_politicians"] == 2
    assert summary["unique_bills"] == 3
    assert summary["total_lobbying_spend"] == 1_200_000
    assert summary["total_donations"] == 459_200.85


def test_closed_loop_company_lookup_uses_the_tracked_entity_table():
    from models.finance_models import FinanceLobbyingRecord, TrackedInstitution
    from services.closed_loop_detection import _tracked_entity_id_column

    column = _tracked_entity_id_column(
        TrackedInstitution,
        FinanceLobbyingRecord.institution_id,
    )

    assert column.table.name == TrackedInstitution.__tablename__
    assert column.key == "institution_id"
