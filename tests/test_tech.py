"""Tests for /tech router endpoints."""


def test_tech_dashboard_stats_200(client):
    """Dashboard stats returns 200 with expected structure."""
    r = client.get("/tech/dashboard/stats")
    assert r.status_code == 200
    data = r.json()
    assert "total_companies" in data
    assert "total_patents" in data
    assert "total_lobbying" in data
    assert "total_contracts" in data
    assert "by_sector" in data
    assert isinstance(data["by_sector"], dict)


def test_tech_dashboard_stats_counts_seeded(client):
    """Seeded tech company shows in counts."""
    r = client.get("/tech/dashboard/stats")
    data = r.json()
    assert data["total_companies"] >= 1


def test_tech_companies_list(client):
    """Companies list returns paginated results."""
    r = client.get("/tech/companies")
    assert r.status_code == 200
    data = r.json()
    assert "total" in data
    assert "companies" in data
    assert isinstance(data["companies"], list)
    assert data["total"] >= 1


def test_tech_companies_search(client):
    """Search filters companies by name."""
    r = client.get("/tech/companies", params={"q": "Test Tech"})
    assert r.status_code == 200
    data = r.json()
    assert data["total"] >= 1


def test_tech_companies_search_no_match(client):
    """Non-matching search returns empty list."""
    r = client.get("/tech/companies", params={"q": "zzz-nonexistent"})
    assert r.status_code == 200
    data = r.json()
    assert data["total"] == 0


def test_tech_company_detail_reports_unsynced_source_status(client):
    """An empty cache must not be presented as authoritative source zero."""
    r = client.get("/tech/companies/test-tech")
    assert r.status_code == 200
    data = r.json()
    assert data["patent_data_status"] == "not_configured"
    assert data["contract_data_status"] == "not_configured"
    assert "last_full_refresh_at" in data


def test_tech_recent_activity(client):
    """Recent activity returns 200 with items list."""
    r = client.get("/tech/dashboard/recent-activity")
    assert r.status_code == 200
    data = r.json()
    assert "items" in data
    assert isinstance(data["items"], list)


def test_tech_trends_count_grants(client, db_session):
    from datetime import date
    from models.tech_models import TechPatent

    path = "/tech/companies/test-tech/trends"
    assert not any(client.get(path).json()["series"]["patents"])
    for number, granted in enumerate([date(2023, 1, 2), date(2023, 12, 31), None]):
        db_session.add(TechPatent(company_id="test-tech", patent_number=str(number),
                                  patent_date=granted, dedupe_hash=f"grant-{number}"))
    db_session.commit()
    data = client.get(path).json()
    assert data["series"]["patents"][data["years"].index(2023)] == 2
    assert sum(data["series"]["patents"]) == 2
