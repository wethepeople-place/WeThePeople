"""Tests for Civic Guide sector and influence tools."""

from types import SimpleNamespace

from services import guide_influence_tools as influence
from services import guide_tools
from routers import guide


class _FakeDb:
    def close(self):
        return None


def test_sector_aliases_and_tool_registration():
    assert influence._normalise_sector("technology") == "tech"
    assert influence._normalise_sector("healthcare") == "health"
    assert influence._normalise_sector("", required=False) is None

    names = {
        schema["function"]["name"]
        for schema in guide_tools.GUIDE_TOOL_SCHEMAS
    }
    assert "search_sector_entities" in names
    assert "get_entity_influence" in names


def test_entity_influence_is_bounded_sourced_and_returns_dated_market_data(monkeypatch):
    config = SimpleNamespace(
        tag="defense",
        entity_label="companies",
        entity_id_field="company_id",
    )
    monkeypatch.setattr(influence, "_sector_configs", lambda: {"defense": config})
    monkeypatch.setattr(influence, "SessionLocal", lambda: _FakeDb())
    monkeypatch.setattr(
        influence,
        "get_entity_detail",
        lambda db, cfg, entity_id: {
            "company_id": entity_id,
            "display_name": "Example Defense",
            "ticker": "EXDF",
            "latest_stock": {"market_cap": 123, "ticker": "EXDF", "snapshot_date": "2026-11-30"},
        },
    )
    monkeypatch.setattr(
        influence,
        "get_entity_lobbying_summary",
        lambda db, cfg, entity_id: {"total_filings": 1, "total_income": 250000},
    )
    monkeypatch.setattr(
        influence,
        "get_entity_lobbying",
        lambda db, cfg, entity_id, limit, offset: {
            "filings": [{
                "filing_uuid": "lda-123",
                "filing_year": 2026,
                "client_name": "Example Defense",
            }]
        },
    )
    monkeypatch.setattr(
        influence,
        "get_entity_donations",
        lambda db, cfg, entity_id, limit, offset: {
            "total": 1,
            "total_amount": 5000,
            "donations": [{
                "candidate_name": "Example Candidate",
                "amount": 5000,
                "source_url": "https://www.fec.gov/data/receipts/example/",
            }],
        },
    )
    monkeypatch.setattr(
        influence,
        "get_entity_contract_summary",
        lambda db, cfg, entity_id: {"total_contracts": 2, "total_amount": 1000000},
    )
    monkeypatch.setattr(
        influence,
        "get_entity_enforcement",
        lambda db, cfg, entity_id, limit, offset: {
            "total": 1,
            "total_penalties": 25000,
            "actions": [{
                "case_title": "Example case",
                "case_url": "https://www.justice.gov/example-case",
            }],
        },
    )

    result = influence.get_entity_influence("defense", "example-defense", limit=6)

    assert result["profile"]["display_name"] == "Example Defense"
    assert "latest_stock" not in result["profile"]
    assert result["market_data"] == {
        "available": True, "market_cap": 123, "ticker": "EXDF",
        "snapshot_date": "2026-11-30", "pe_ratio": None, "profit_margin": None, "eps": None,
        "source_url": "https://app.wethepeople.place/defense/example-defense",
    }
    assert result["lobbying"]["filings"][0]["source_url"].endswith("/lda-123/")
    assert result["enforcement"]["actions"][0]["source_url"].startswith("https://")
    urls = {source["url"] for source in result["sources"]}
    assert "https://www.fec.gov/data/receipts/example/" in urls
    assert "https://www.usaspending.gov/" in urls
    assert len(result["sources"]) <= 12


def test_influence_tool_rejects_unknown_sector():
    try:
        influence.get_entity_influence("unknown", "example", limit=4)
    except ValueError as exc:
        assert "Sector must be" in str(exc)
    else:
        raise AssertionError("unknown sector must fail closed")


def test_verified_influence_result_has_readable_provider_fallback():
    result = guide._format_verified_tool_result(
        [{
            "profile": {"display_name": "Example Defense"},
            "profile_path": "/defense/example-defense",
            "lobbying": {"summary": {"total_filings": 4, "total_income": 250000}},
            "donations": {"total_records": 3, "total_amount": 15000},
            "contracts": {"total_contracts": 2, "total_amount": 1000000},
            "enforcement": {"total_records": 1, "total_penalties": 25000},
        }],
        {"https://www.fec.gov/example": "FEC record"},
    )

    assert result["answer"].startswith("Here is the documented influence summary for Example Defense")
    assert "Lobbying: 4 filings" in result["answer"]
    assert result["action"]["path"] == "/defense/example-defense"
    assert result["sources"] == [{
        "label": "FEC record",
        "url": "https://www.fec.gov/example",
    }]

def test_search_then_influence_uses_sector_database(engine, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    monkeypatch.setattr(influence, "SessionLocal", sessionmaker(bind=engine))
    for ticker, sector, expected_path in [
        ("TSTB", "finance", "/finance/test-bank"),
        ("TTCH", "tech", "/technology/test-tech"),
        ("TDEF", "defense", "/defense/test-defense"),
        ("TPHA", "health", "/health/test-health"),
    ]:
        search = guide_tools.execute_guide_tool(
            "search_sector_entities", {"query": ticker, "sector": "", "limit": 3}
        )
        match = search["matches"][0]
        assert match["sector"] == sector
        assert match["profile_path"] == expected_path
        result = guide_tools.execute_guide_tool(
            "get_entity_influence", {"sector": sector, "entity_id": match["entity_id"], "limit": 2}
        )
        assert result["profile_path"] == expected_path
        profile_url = f"https://app.wethepeople.place{expected_path}"
        assert match["source_url"] == profile_url
        assert profile_url in {source["url"] for source in result["sources"]}
        assert result["profile"]["ticker"] == ticker
        assert result["market_data"]["available"] is False
        assert len(result["donations"]["records"]) <= 2


def test_technology_profile_button_uses_same_route_as_citation():
    canonical = influence._profile_path("tech", "microsoft")
    citation = influence._profile_url(canonical)
    for proposed in (canonical, "/tech/microsoft", "/tech/companies/microsoft"):
        action = guide._normalise_action({
            "type": "navigate", "path": proposed, "label": "Open Microsoft profile",
        })
        assert action["path"] == "/technology/microsoft"
        assert influence._profile_url(action["path"]) == citation
