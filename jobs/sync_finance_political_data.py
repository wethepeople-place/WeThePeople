"""
Finance Sector Political Data Sync

Fetches lobbying, government contracts, and enforcement data
for tracked financial institutions.

Sources:
- Senate LDA (lobbying disclosures)
- USASpending.gov (government contracts)

Usage:
    python jobs/sync_finance_political_data.py
    python jobs/sync_finance_political_data.py --institution jpmorgan
    python jobs/sync_finance_political_data.py --skip-lobbying
"""

import os
from connectors.senate_lda import LDA_BASE, POLITE_DELAY, lda_request_headers
from connectors.usaspending import (
    award_parent_key,
    fetch_contracts as fetch_usaspending_contracts,
)
import sys
import hashlib
import argparse
import logging
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models.database import Base
from models.finance_models import (
    TrackedInstitution,
    FinanceLobbyingRecord,
    FinanceGovernmentContract,
)
from utils.db_compat import is_sqlite, set_pragmas_if_sqlite

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("sync_finance_political")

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


def fetch_lobbying(session, inst: TrackedInstitution):
    """Fetch lobbying disclosures from Senate LDA API with full pagination."""
    import time
    search_name = inst.display_name
    current_year = datetime.now(timezone.utc).year
    start_year = int(os.getenv("LDA_SYNC_START_YEAR", "2020"))
    years = list(range(current_year, start_year - 1, -1))

    count = 0
    for year in years:
        page_url = LDA_BASE
        page_num = 0

        while page_url:
            params = {
                "client_name": search_name,
                "filing_year": year,
                "page_size": 25,  # API max
            }
            try:
                time.sleep(POLITE_DELAY)  # LDA.gov anonymous limit: 15 requests/minute
                if page_num == 0:
                    resp = requests.get(page_url, params=params,
                                        headers=lda_request_headers(), timeout=30)
                else:
                    resp = requests.get(page_url,
                                        headers=lda_request_headers(), timeout=30)
                resp.raise_for_status()
                data = resp.json()
            except Exception as e:
                log.warning(f"  [{inst.institution_id}] Senate LDA error ({year}, page {page_num}): {e}")
                break

            for r in data.get("results", []):
                filing_uuid = r.get("filing_uuid", "")
                dedupe = md5(f"{inst.institution_id}:lda:{filing_uuid}")
                if session.query(FinanceLobbyingRecord).filter_by(dedupe_hash=dedupe).first():
                    continue

                issues = []
                gov_entities = set()
                descriptions = []
                for activity in (r.get("lobbying_activities") or []):
                    issue_code = activity.get("general_issue_code_display")
                    if issue_code:
                        issues.append(issue_code)
                    desc = activity.get("description") or ""
                    if desc.strip():
                        descriptions.append(desc.strip())
                    for entity in (activity.get("government_entities") or []):
                        name = entity.get("name") if isinstance(entity, dict) else str(entity)
                        if name:
                            gov_entities.add(name)

                try:
                    nested = session.begin_nested()
                    session.add(FinanceLobbyingRecord(
                        institution_id=inst.institution_id,
                        filing_uuid=filing_uuid,
                        filing_year=r.get("filing_year", 0),
                        filing_period=r.get("filing_period_display"),
                        income=_safe_float(r.get("income")),
                        expenses=_safe_float(r.get("expenses")),
                        registrant_name=(r.get("registrant") or {}).get("name"),
                        client_name=(r.get("client") or {}).get("name"),
                        lobbying_issues=", ".join(sorted(set(issues))) if issues else None,
                        government_entities=", ".join(sorted(gov_entities)) if gov_entities else None,
                        specific_issues=" || ".join(descriptions) if descriptions else None,
                        dedupe_hash=dedupe,
                    ))
                    nested.commit()
                    count += 1
                except IntegrityError:
                    nested.rollback()

            # Commit after each page
            if count > 0:
                session.commit()

            page_url = data.get("next")
            page_num += 1

    try:
        session.commit()
    except IntegrityError:
        session.rollback()
    log.info(f"  [{inst.institution_id}] {count} new lobbying filings")
    return count


# ─── USASpending Contracts ────────────────────────────────────

def fetch_contracts(session, inst: TrackedInstitution):
    """Fetch strict recipient matches and store one row per parent award."""
    results = fetch_usaspending_contracts(
        inst.display_name,
        start_date="2007-01-01",
        end_date=datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        strict_match=True,
        dedupe_modifications=True,
    )

    existing = session.query(FinanceGovernmentContract).filter_by(
        institution_id=inst.institution_id
    ).all()
    by_parent = {}
    for row in existing:
        parent = award_parent_key(row.award_id or "") or row.award_id or str(row.id)
        current = by_parent.get(parent)
        if current is None:
            by_parent[parent] = row
        elif (row.award_amount or 0) > (current.award_amount or 0):
            session.delete(current)
            by_parent[parent] = row
        else:
            session.delete(row)
    session.flush()

    created = 0
    updated = 0
    for award in results:
        award_id = award.get("award_id") or ""
        parent = award_parent_key(award_id) or award_id
        row = by_parent.get(parent)
        if row is None:
            row = FinanceGovernmentContract(institution_id=inst.institution_id)
            session.add(row)
            by_parent[parent] = row
            created += 1
        else:
            updated += 1

        row.award_id = award_id
        row.award_amount = award.get("award_amount")
        row.awarding_agency = award.get("awarding_agency")
        row.description = award.get("description")
        row.start_date = parse_date(award.get("start_date"))
        row.end_date = parse_date(award.get("end_date"))
        row.contract_type = award.get("contract_type")
        row.dedupe_hash = md5(f"{inst.institution_id}:usa:{parent}")

    session.commit()
    log.info(
        f"  [{inst.institution_id}] {created} new, {updated} refreshed contracts "
        f"({len(results)} subject-verified parent awards)"
    )
    return created


# ─── Main ─────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Sync finance sector political data")
    parser.add_argument("--institution", type=str, help="Sync only this institution_id")
    parser.add_argument("--skip-lobbying", action="store_true")
    parser.add_argument("--skip-contracts", action="store_true")
    args = parser.parse_args()

    Base.metadata.create_all(engine)
    session = Session()

    try:
        query = session.query(TrackedInstitution).filter_by(is_active=1)
        if args.institution:
            query = query.filter_by(institution_id=args.institution)

        institutions = query.all()
        log.info(f"Syncing political data for {len(institutions)} finance institutions")

        totals = {"lobbying": 0, "contracts": 0}

        for inst in institutions:
            inst_id = inst.institution_id
            log.info(f"── {inst.display_name} ({inst_id}) ──")

            try:
                if not args.skip_lobbying:
                    totals["lobbying"] += fetch_lobbying(session, inst)

                if not args.skip_contracts:
                    totals["contracts"] += fetch_contracts(session, inst)
            except Exception as e:
                log.error(f"FAILED {inst_id}: {e}", exc_info=True)
                # NOTE: totals may be slightly inaccurate if lobbying succeeded but contracts failed
                session.rollback()

        log.info(f"Done. Lobbying: {totals['lobbying']} new, Contracts: {totals['contracts']} new")
    finally:
        session.close()


if __name__ == "__main__":
    main()
