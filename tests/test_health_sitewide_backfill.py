from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from config.health_sources import (
    HEALTH_SOURCE_ALIASES,
    client_matches_alias,
    get_source_aliases,
)
from jobs.audit_health_political_data import build_report
from models.database import Base
from models.health_models import (
    HealthGovernmentContract,
    HealthLobbyingRecord,
    TrackedCompany,
)


def test_priority_health_aliases_are_strict_and_source_specific():
    expected = {
        "astrazeneca",
        "baxter",
        "bayer",
        "gsk",
        "medtronic",
        "merck",
        "novartis",
        "roche",
        "sanofi",
        "unitedhealth",
    }
    assert expected <= HEALTH_SOURCE_ALIASES.keys()

    roche_aliases = get_source_aliases("roche", "contracts", "Roche Holding AG")
    assert client_matches_alias("GENENTECH INC.", roche_aliases)
    assert not client_matches_alias("Roche Bros. Supermarkets", roche_aliases)

    merck_aliases = get_source_aliases("merck", "lobbying", "Merck & Co. Inc.")
    assert client_matches_alias("Merck Sharp & Dohme LLC", merck_aliases)
    assert not client_matches_alias("Merck KGaA", merck_aliases)


def test_health_political_audit_reports_coverage_and_pollution():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()
    try:
        session.add(TrackedCompany(
            company_id="merck",
            display_name="Merck & Co. Inc.",
            ticker="MRK",
            sector_type="pharma",
            is_active=1,
        ))
        session.flush()
        session.add(HealthGovernmentContract(
            company_id="merck",
            award_id="TEST-1",
            dedupe_hash="contract-test-1",
        ))
        session.add_all([
            HealthLobbyingRecord(
                company_id="merck",
                filing_uuid="valid",
                filing_year=2026,
                client_name="Merck Sharp & Dohme LLC",
                dedupe_hash="lobby-valid",
            ),
            HealthLobbyingRecord(
                company_id="merck",
                filing_uuid="invalid",
                filing_year=2026,
                client_name="Merck KGaA",
                dedupe_hash="lobby-invalid",
            ),
        ])
        session.commit()

        report = build_report(session, ["merck"])
        assert report["summary"]["companies"] == 1
        assert report["summary"]["companies_with_contracts"] == 1
        assert report["summary"]["companies_with_invalid_lobbying"] == 1
        assert report["companies"][0]["invalid_lobbying_clients"] == ["Merck KGaA"]
    finally:
        session.close()
