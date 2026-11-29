"""Fill missing tracked-entity SEC CIKs from the official SEC ticker file."""

import argparse
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import SessionLocal
from models.health_models import TrackedCompany
from models.finance_models import TrackedInstitution
from models.tech_models import TrackedTechCompany
from models.energy_models import TrackedEnergyCompany
from models.transportation_models import TrackedTransportationCompany
from models.defense_models import TrackedDefenseCompany
from models.chemicals_models import TrackedChemicalCompany
from models.agriculture_models import TrackedAgricultureCompany
from models.telecom_models import TrackedTelecomCompany
from models.education_models import TrackedEducationCompany


SECTOR_MODELS = {
    "health": TrackedCompany,
    "finance": TrackedInstitution,
    "technology": TrackedTechCompany,
    "energy": TrackedEnergyCompany,
    "transportation": TrackedTransportationCompany,
    "defense": TrackedDefenseCompany,
    "chemicals": TrackedChemicalCompany,
    "agriculture": TrackedAgricultureCompany,
    "telecom": TrackedTelecomCompany,
    "education": TrackedEducationCompany,
}

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_USER_AGENT = os.getenv(
    "SEC_USER_AGENT",
    "WeThePeople/1.0 (wethepeopleforus@gmail.com)",
)


def normalize_ticker(value: str | None) -> str:
    return (value or "").strip().upper().replace(".", "-")


def fetch_ticker_ciks() -> dict[str, str]:
    response = requests.get(
        SEC_TICKERS_URL,
        headers={"User-Agent": SEC_USER_AGENT, "Accept": "application/json"},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    result: dict[str, str] = {}
    for record in payload.values():
        ticker = normalize_ticker(record.get("ticker"))
        cik = record.get("cik_str")
        if ticker and cik is not None:
            result[ticker] = str(cik).zfill(10)
    return result


def backfill_sector(sector: str) -> tuple[int, int, int]:
    model = SECTOR_MODELS[sector]
    ticker_ciks = fetch_ticker_ciks()
    db = SessionLocal()
    updated = 0
    missing_ticker = 0
    unmatched = 0
    try:
        entities = db.query(model).filter(model.is_active == 1).all()
        for entity in entities:
            if (entity.sec_cik or "").strip():
                continue
            ticker = normalize_ticker(entity.ticker)
            if not ticker:
                missing_ticker += 1
                continue
            cik = ticker_ciks.get(ticker)
            if not cik:
                unmatched += 1
                continue
            entity.sec_cik = cik
            updated += 1
        db.commit()
    finally:
        db.close()
    return updated, missing_ticker, unmatched


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sector", required=True, choices=sorted(SECTOR_MODELS))
    args = parser.parse_args()
    updated, missing_ticker, unmatched = backfill_sector(args.sector)
    print(
        f"{args.sector}: updated_ciks={updated}; "
        f"missing_ticker={missing_ticker}; unmatched_ticker={unmatched}"
    )


if __name__ == "__main__":
    main()
