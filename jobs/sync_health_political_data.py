"""
Health Sector Political Data Sync

Fetches lobbying, government contracts, and enforcement data
for tracked health companies.

Sources:
- Senate LDA (lobbying disclosures)
- USASpending.gov (government contracts)
- FDA Warning Letters / DOJ pharma enforcement (curated + scraped)

Usage:
    python jobs/sync_health_political_data.py
    python jobs/sync_health_political_data.py --company pfizer
    python jobs/sync_health_political_data.py --skip-lobbying --skip-contracts
"""

import os
from connectors.senate_lda import LDA_BASE, POLITE_DELAY, lda_request_headers
from connectors.usaspending import fetch_contracts as fetch_usaspending_contracts
import sys
import hashlib
import argparse
import logging
from datetime import datetime

import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import Base
from models.health_models import (
    TrackedCompany,
    HealthLobbyingRecord,
    HealthGovernmentContract,
)
from config.health_sources import client_matches_alias, get_source_aliases
from utils.db_compat import is_sqlite, set_pragmas_if_sqlite

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_health_political")

DB_PATH = os.getenv("DATABASE_URL", "sqlite:///wethepeople.db")

engine = create_engine(DB_PATH, connect_args={"check_same_thread": False} if "sqlite" in DB_PATH else {})

import sqlalchemy.event as sa_event

if is_sqlite():
    @sa_event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_conn, connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=60000")
        cursor.close()

Session = sessionmaker(bind=engine)


def md5(text: str) -> str:
    return hashlib.md5(text.encode()).hexdigest()


def parse_date(val):
    """Parse YYYY-MM-DD string to date object, or return None."""
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.date()
    s = str(val).strip()[:10]
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


# ─── Senate LDA Lobbying ─────────────────────────────────────

def _safe_float(val):
    """Convert to float, preserving None for nullable fields."""
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def fetch_lobbying(
    session,
    company: TrackedCompany,
    replace_existing: bool = False,
):
    """Fetch LDA filings for verified company-family aliases only."""
    import time

    search_names = get_source_aliases(
        company.company_id,
        "lobbying",
        company.display_name,
    )
    current_year = datetime.now().year
    start_year = int(os.getenv("LDA_SYNC_START_YEAR", "2020"))
    years = list(range(current_year, start_year - 1, -1))

    fetched: dict[str, dict] = {}
    successful_requests = 0
    request_failed = False
    for search_name in search_names:
        for year in years:
            page_url = LDA_BASE
            page_num = 0
            while page_url:
                params = {
                    "client_name": search_name,
                    "filing_year": year,
                    "page_size": 25,
                }
                try:
                    time.sleep(POLITE_DELAY)
                    if page_num == 0:
                        resp = requests.get(
                            page_url,
                            params=params,
                            headers=lda_request_headers(),
                            timeout=30,
                        )
                    else:
                        resp = requests.get(
                            page_url,
                            headers=lda_request_headers(),
                            timeout=30,
                        )
                    resp.raise_for_status()
                    payload = resp.json()
                    successful_requests += 1
                except Exception as exc:
                    request_failed = True
                    log.warning(
                        "  [%s] Senate LDA error for '%s' (%s, page %s): %s",
                        company.company_id,
                        search_name,
                        year,
                        page_num,
                        exc,
                    )
                    break

                for row in payload.get("results", []):
                    client_name = (row.get("client") or {}).get("name")
                    if not client_matches_alias(client_name, search_names):
                        continue
                    filing_uuid = row.get("filing_uuid", "")
                    if filing_uuid:
                        fetched[filing_uuid] = row

                page_url = payload.get("next")
                page_num += 1

    if replace_existing:
        if request_failed or successful_requests == 0 or not fetched:
            raise RuntimeError(
                f"Refusing to replace lobbying data for {company.company_id}: "
                "the source did not return a complete verified result"
            )
        session.query(HealthLobbyingRecord).filter_by(
            company_id=company.company_id
        ).delete(synchronize_session=False)
        session.flush()

    count = 0
    for filing_uuid, row in fetched.items():
        dedupe = md5(f"{company.company_id}:lda:{filing_uuid}")
        if session.query(HealthLobbyingRecord).filter_by(dedupe_hash=dedupe).first():
            continue

        issues = []
        government_entities = set()
        descriptions = []
        for activity in row.get("lobbying_activities") or []:
            issue_code = activity.get("general_issue_code_display")
            if issue_code:
                issues.append(issue_code)
            description = (activity.get("description") or "").strip()
            if description:
                descriptions.append(description)
            for entity in activity.get("government_entities") or []:
                name = entity.get("name") if isinstance(entity, dict) else str(entity)
                if name:
                    government_entities.add(name)

        session.add(HealthLobbyingRecord(
            company_id=company.company_id,
            filing_uuid=filing_uuid,
            filing_year=row.get("filing_year", 0),
            filing_period=row.get("filing_period_display"),
            income=_safe_float(row.get("income")),
            expenses=_safe_float(row.get("expenses")),
            registrant_name=(row.get("registrant") or {}).get("name"),
            client_name=(row.get("client") or {}).get("name"),
            lobbying_issues=", ".join(sorted(set(issues))) if issues else None,
            government_entities=", ".join(sorted(government_entities)) if government_entities else None,
            specific_issues=" || ".join(descriptions) if descriptions else None,
            dedupe_hash=dedupe,
        ))
        count += 1

    if count or replace_existing:
        session.commit()
    log.info(
        "  [%s] %d lobbying filings saved from %d strict aliases",
        company.company_id,
        count,
        len(search_names),
    )
    return count


# ─── USASpending Contracts ────────────────────────────────────

def fetch_contracts(
    session,
    company: TrackedCompany,
    replace_existing: bool = False,
):
    """Fetch verified parent and subsidiary awards through the shared connector."""
    search_names = get_source_aliases(
        company.company_id,
        "contracts",
        company.usaspending_recipient_name or company.display_name,
    )
    fetched: dict[str, dict] = {}
    for search_name in search_names:
        rows = fetch_usaspending_contracts(
            search_name,
            start_date="2015-01-01",
            end_date=datetime.now().strftime("%Y-%m-%d"),
            strict_match=True,
        )
        for row in rows:
            award_id = row.get("award_id") or row.get("dedupe_hash")
            previous = fetched.get(award_id)
            if previous is None or (row.get("award_amount") or 0) > (
                previous.get("award_amount") or 0
            ):
                fetched[award_id] = row

    if replace_existing:
        existing_count = session.query(HealthGovernmentContract).filter_by(
            company_id=company.company_id
        ).count()
        if existing_count and not fetched:
            raise RuntimeError(
                f"Refusing to replace {existing_count} contracts for "
                f"{company.company_id}: the source returned no verified awards"
            )
        session.query(HealthGovernmentContract).filter_by(
            company_id=company.company_id
        ).delete(synchronize_session=False)
        session.flush()

    count = 0
    for row in fetched.values():
        award_id = row.get("award_id", "")
        dedupe = md5(f"{company.company_id}:usa:{award_id}")
        if session.query(HealthGovernmentContract).filter_by(dedupe_hash=dedupe).first():
            continue

        session.add(HealthGovernmentContract(
            company_id=company.company_id,
            award_id=award_id,
            award_amount=row.get("award_amount"),
            awarding_agency=row.get("awarding_agency"),
            description=row.get("description"),
            start_date=parse_date(row.get("start_date")),
            end_date=parse_date(row.get("end_date")),
            contract_type=row.get("contract_type"),
            dedupe_hash=dedupe,
        ))
        count += 1

    if count or replace_existing:
        session.commit()
    log.info(
        "  [%s] %d contracts saved from %d legal-name aliases",
        company.company_id,
        count,
        len(search_names),
    )
    return count


# ─── Main ─────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Sync health sector political data")
    parser.add_argument("--company", type=str, help="Sync only this company_id")
    parser.add_argument("--skip-lobbying", action="store_true")
    parser.add_argument("--skip-contracts", action="store_true")
    parser.add_argument(
        "--replace-existing",
        action="store_true",
        help="Replace this company's lobbying/contracts after complete source fetches",
    )
    args = parser.parse_args()
    if args.replace_existing and not args.company:
        parser.error("--replace-existing requires --company")

    Base.metadata.create_all(engine)
    session = Session()

    try:
        query = session.query(TrackedCompany).filter_by(is_active=1)
        if args.company:
            query = query.filter_by(company_id=args.company)

        companies = query.all()
        log.info(f"Syncing political data for {len(companies)} health companies")

        totals = {"lobbying": 0, "contracts": 0}

        for co in companies:
            co_id = co.company_id
            log.info(f"── {co.display_name} ({co_id}) ──")

            try:
                if not args.skip_lobbying:
                    totals["lobbying"] += fetch_lobbying(
                        session, co, replace_existing=args.replace_existing
                    )

                if not args.skip_contracts:
                    totals["contracts"] += fetch_contracts(
                        session, co, replace_existing=args.replace_existing
                    )
            except Exception as e:
                log.error(f"FAILED {co_id}: {e}", exc_info=True)
                # NOTE: totals may be slightly inaccurate if lobbying succeeded but contracts failed
                session.rollback()

        log.info(f"Done. Lobbying: {totals['lobbying']} new, Contracts: {totals['contracts']} new")
    finally:
        session.close()


if __name__ == "__main__":
    main()
