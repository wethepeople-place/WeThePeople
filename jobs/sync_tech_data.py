"""
Technology Sector Data Sync Job

Fetches data from SEC EDGAR, USPTO PatentsView, USASpending.gov,
and Alpha Vantage. Ingests with deduplication.

Usage:
    python jobs/sync_tech_data.py
    python jobs/sync_tech_data.py --company-id apple
    python jobs/sync_tech_data.py --skip-sec --skip-patents
"""

import argparse
import re
import sys
from calendar import monthrange
from pathlib import Path
from datetime import datetime, date, timedelta, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import SessionLocal
from models.tech_models import (
    TrackedTechCompany,
    SECTechFiling,
    TechPatent,
    GovernmentContract,
    LobbyingRecord,
    FTCEnforcement,
)
from models.market_models import StockFundamentals
from connectors.sec_edgar import fetch_company_submissions, extract_filings
# Patent ingest migrated from PatentsView (retired by USPTO May 2026)
# to the USPTO Open Data Portal. The new connector exposes the same
# `fetch_patents(assignee_name, date_from, limit)` signature, so the
# rest of the sync job is unchanged. The old connector still exists
# as a deprecation shim that returns []; importing from there would
# silently produce no data, hence the explicit switch here.
from connectors.uspto_odp import fetch_patents
from connectors.usaspending import USASpendingResultCapError, fetch_contracts
from connectors.alpha_vantage import fetch_company_overview
from connectors.senate_lda import fetch_lobbying_filings
from connectors.ftc_cases import fetch_ftc_cases, get_curated_enforcement_actions
from utils.logging import get_logger, setup_logging
from utils.company_source_identities import (
    get_tech_usaspending_identity,
    get_tech_uspto_assignee_patterns,
)

setup_logging()
logger = get_logger(__name__)

# Commit every BATCH_SIZE records to avoid holding SQLite write lock too long
BATCH_SIZE = 50


def _parse_date(val) -> date | None:
    """Parse YYYY-MM-DD string or return None. Handles YYYYMMDD too."""
    if val is None:
        return None
    if isinstance(val, date):
        return val
    s = str(val).strip()
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        pass
    try:
        if len(s) >= 8 and s[:8].isdigit():
            return datetime.strptime(s[:8], "%Y%m%d").date()
    except (ValueError, TypeError):
        pass
    return None


def sync_sec_filings(company: TrackedTechCompany, db) -> int:
    """Sync SEC filings for tech companies with sec_cik."""
    if not company.sec_cik:
        logger.info("Skipping SEC for %s (no CIK)", company.company_id)
        return 0

    submissions = fetch_company_submissions(company.sec_cik)
    if not submissions:
        return 0

    filings = extract_filings(
        submissions,
        form_types=["10-K", "10-Q", "8-K", "DEF 14A", "S-1"],
    )

    inserted = 0
    for f in filings:
        dedupe = f["dedupe_hash"]
        exists = db.query(SECTechFiling).filter_by(accession_number=f["accession_number"]).first()
        if exists:
            continue

        record = SECTechFiling(
            company_id=company.company_id,
            accession_number=f["accession_number"],
            form_type=f["form_type"],
            filing_date=_parse_date(f.get("filing_date")),
            primary_doc_url=f.get("filing_url"),
            filing_url=f.get("index_url"),
            description=f.get("description"),
            dedupe_hash=dedupe,
        )
        db.add(record)
        inserted += 1
        if inserted % BATCH_SIZE == 0:
            db.commit()

    if inserted % BATCH_SIZE != 0:
        db.commit()
    logger.info("SEC filings for %s: %d new of %d total", company.company_id, inserted, len(filings))
    return inserted


def sync_patents(company: TrackedTechCompany, db) -> int:
    """Sync USPTO patents from PatentsView for tech companies."""
    assignee_patterns = get_tech_uspto_assignee_patterns(
        company.company_id,
        company.uspto_assignee_name,
    )
    if not assignee_patterns:
        logger.info("Skipping patents for %s (no assignee name)", company.company_id)
        return 0

    # ODP is bulk-data only. This call is retained for companies that can use
    # a future incremental connector; today it returns [] and the historical
    # ingest is handled by jobs/backfill_tech_patents.py.
    patents = fetch_patents(assignee_patterns[0])
    inserted = 0
    for p in patents:
        # Dedupe on patent_number (unique constraint)
        exists = db.query(TechPatent).filter_by(patent_number=p["patent_number"]).first()
        if exists:
            continue

        record = TechPatent(
            company_id=company.company_id,
            patent_number=p["patent_number"],
            patent_title=p.get("patent_title"),
            patent_date=_parse_date(p.get("patent_date")),
            patent_abstract=p.get("patent_abstract"),
            num_claims=p.get("num_claims"),
            cpc_codes=p.get("cpc_codes"),
            dedupe_hash=p["dedupe_hash"],
        )
        db.add(record)
        inserted += 1
        if inserted % BATCH_SIZE == 0:
            db.commit()

    if inserted % BATCH_SIZE != 0:
        db.commit()
    logger.info("Patents for %s: %d new of %d total", company.company_id, inserted, len(patents))
    return inserted


def _contract_parent_key(award_id: str) -> str:
    """Collapse USAspending modification suffixes to a stable award key."""
    return re.sub(r"[-_][PAM]\d+$", "", str(award_id or ""), flags=re.IGNORECASE)


def _current_fiscal_year(today: date | None = None) -> int:
    today = today or date.today()
    return today.year + 1 if today.month >= 10 else today.year


def _fiscal_year_months(fiscal_year: int) -> list[tuple[str, str]]:
    """Return non-overlapping monthly dates for one federal fiscal year."""
    periods = []
    for month in (10, 11, 12):
        year = fiscal_year - 1
        periods.append(
            (f"{year}-{month:02d}-01", f"{year}-{month:02d}-{monthrange(year, month)[1]:02d}")
        )
    for month in range(1, 10):
        periods.append(
            (
                f"{fiscal_year}-{month:02d}-01",
                f"{fiscal_year}-{month:02d}-{monthrange(fiscal_year, month)[1]:02d}",
            )
        )
    return periods


def _fetch_contract_period(identity, start_date: str | None, end_date: str | None):
    """Fetch one period, recursively splitting it if USAspending caps it."""
    try:
        return fetch_contracts(
            identity.search_text,
            start_date=start_date,
            end_date=end_date,
            allowed_recipient_patterns=list(identity.allowed_recipient_patterns) or None,
            fail_on_page_cap=True,
        )
    except USASpendingResultCapError:
        if not start_date or not end_date:
            raise
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date)
        if start >= end:
            raise
        midpoint = start + timedelta(days=(end - start).days // 2)
        logger.warning(
            "Splitting capped USAspending period for %s: %s through %s",
            identity.search_text,
            start_date,
            end_date,
        )
        return _fetch_contract_period(identity, start.isoformat(), midpoint.isoformat()) + _fetch_contract_period(
            identity,
            (midpoint + timedelta(days=1)).isoformat(),
            end.isoformat(),
        )


def sync_government_contracts(
    company: TrackedTechCompany,
    db,
    dry_run: bool = False,
    contract_start_date: str | None = None,
    contract_end_date: str | None = None,
) -> int:
    """Sync federal contracts using audited company-family identities."""
    identity = get_tech_usaspending_identity(
        company.company_id,
        company.usaspending_recipient_name,
    )
    if not identity:
        logger.info("Skipping contracts for %s (no recipient name)", company.company_id)
        return 0

    company_id = company.company_id
    existing_rows = (
        db.query(
            GovernmentContract.id,
            GovernmentContract.award_id,
            GovernmentContract.dedupe_hash,
            GovernmentContract.award_amount,
        )
        .filter_by(company_id=company_id)
        .all()
    )
    existing_count = len(existing_rows)
    # Keep only lightweight identifiers in memory.  Large recipients can have
    # hundreds of thousands of awards; retaining every ORM object (and every
    # fetched month) caused the production container to be OOM-killed.
    existing_by_parent = {
        _contract_parent_key(row.award_id) or row.dedupe_hash: (
            row.id,
            row.award_amount,
        )
        for row in existing_rows
    }
    if bool(contract_start_date) != bool(contract_end_date):
        raise ValueError("contract_start_date and contract_end_date must be provided together")

    query_periods = [(None, None)]
    if contract_start_date and contract_end_date:
        start = date.fromisoformat(contract_start_date)
        end = date.fromisoformat(contract_end_date)
        if start > end:
            raise ValueError("contract_start_date must not be after contract_end_date")
        query_periods = [(start.isoformat(), end.isoformat())]
    elif identity.backfill_start_fiscal_year:
        current_fy = _current_fiscal_year()
        # First successful ingest gets the complete supported history. Routine
        # weekly refreshes only revisit the current and previous fiscal year.
        if existing_count == 0:
            fiscal_years = list(range(identity.backfill_start_fiscal_year, current_fy + 1))
        else:
            fiscal_years = [current_fy - 1, current_fy]
        query_periods = [
            period
            for fiscal_year in fiscal_years
            for period in _fiscal_year_months(fiscal_year)
        ]

    inserted_keys = set()
    updated_keys = set()
    source_parent_keys = set()

    for start_date, end_date in query_periods:
        logger.info(
            "Fetching contracts for %s: %s through %s",
            company_id,
            start_date or "all-time",
            end_date or "all-time",
        )
        fetched = _fetch_contract_period(identity, start_date, end_date)

        # Dedupe only the bounded period, then persist it before fetching the
        # next one.  This keeps memory proportional to one month instead of a
        # recipient's full lifetime history.
        period_by_parent = {}
        for contract in fetched:
            parent_key = _contract_parent_key(contract.get("award_id")) or contract["dedupe_hash"]
            source_parent_keys.add(parent_key)
            previous = period_by_parent.get(parent_key)
            if previous is None or (contract.get("award_amount") or 0) > (
                previous.get("award_amount") or 0
            ):
                period_by_parent[parent_key] = contract

        period_changed = False
        pending_new = []
        for parent_key, contract in period_by_parent.items():
            existing_info = existing_by_parent.get(parent_key)
            if existing_info:
                if dry_run:
                    if parent_key not in inserted_keys:
                        updated_keys.add(parent_key)
                    continue

                record_id, previous_amount = existing_info
                if (contract.get("award_amount") or 0) < (previous_amount or 0):
                    continue
                existing_parent = db.get(GovernmentContract, record_id)
                if existing_parent is None:
                    continue
                existing_parent.award_id = (
                    contract.get("award_id") or existing_parent.award_id
                )
                existing_parent.award_amount = contract.get("award_amount")
                existing_parent.awarding_agency = contract.get("awarding_agency")
                existing_parent.description = contract.get("description")
                existing_parent.start_date = _parse_date(contract.get("start_date"))
                existing_parent.end_date = _parse_date(contract.get("end_date"))
                existing_parent.contract_type = contract.get("contract_type")
                existing_by_parent[parent_key] = (
                    record_id,
                    contract.get("award_amount"),
                )
                updated_keys.add(parent_key)
                period_changed = True
                continue

            if parent_key in inserted_keys:
                continue

            # Cross-company safety: dedupe_hash is globally unique in this table.
            exists = (
                db.query(GovernmentContract.id)
                .filter_by(dedupe_hash=contract["dedupe_hash"])
                .first()
            )
            if exists:
                continue

            inserted_keys.add(parent_key)
            if dry_run:
                continue

            record = GovernmentContract(
                company_id=company_id,
                award_id=contract.get("award_id"),
                award_amount=contract.get("award_amount"),
                awarding_agency=contract.get("awarding_agency"),
                description=contract.get("description"),
                start_date=_parse_date(contract.get("start_date")),
                end_date=_parse_date(contract.get("end_date")),
                contract_type=contract.get("contract_type"),
                dedupe_hash=contract["dedupe_hash"],
            )
            db.add(record)
            pending_new.append((parent_key, record))
            period_changed = True

        if not dry_run and period_changed:
            db.flush()
            for parent_key, record in pending_new:
                existing_by_parent[parent_key] = (
                    record.id,
                    record.award_amount,
                )
            db.commit()
            # Release ORM state from the completed window; the lightweight
            # parent-key map is sufficient for later-window deduplication.
            db.expire_all()

    if dry_run:
        db.rollback()
    inserted = len(inserted_keys)
    updated = len(updated_keys)
    logger.info(
        "Contracts for %s%s: %d new, %d refreshed of %d source awards",
        company_id,
        " (dry run)" if dry_run else "",
        inserted,
        updated,
        len(source_parent_keys),
    )
    return inserted


def sync_stock_fundamentals(company: TrackedTechCompany, db) -> int:
    """Ingest stock fundamentals from Alpha Vantage for tech companies with tickers."""
    if not company.ticker:
        logger.info("Skipping stock for %s (no ticker)", company.company_id)
        return 0

    overview = fetch_company_overview(company.ticker)
    if not overview:
        return 0

    dedupe = overview["dedupe_hash"]
    exists = db.query(StockFundamentals).filter_by(dedupe_hash=dedupe).first()
    if exists:
        return 0

    record = StockFundamentals(
        entity_type="tech_company",
        entity_id=company.company_id,
        ticker=company.ticker,
        snapshot_date=_parse_date(overview.get("snapshot_date")),
        market_cap=overview.get("market_cap"),
        pe_ratio=overview.get("pe_ratio"),
        forward_pe=overview.get("forward_pe"),
        peg_ratio=overview.get("peg_ratio"),
        price_to_book=overview.get("price_to_book"),
        eps=overview.get("eps"),
        revenue_ttm=overview.get("revenue_ttm"),
        profit_margin=overview.get("profit_margin"),
        operating_margin=overview.get("operating_margin"),
        return_on_equity=overview.get("return_on_equity"),
        dividend_yield=overview.get("dividend_yield"),
        dividend_per_share=overview.get("dividend_per_share"),
        week_52_high=overview.get("week_52_high"),
        week_52_low=overview.get("week_52_low"),
        day_50_moving_avg=overview.get("day_50_moving_avg"),
        day_200_moving_avg=overview.get("day_200_moving_avg"),
        sector=overview.get("sector"),
        industry=overview.get("industry"),
        description=overview.get("description"),
        dedupe_hash=dedupe,
    )
    db.add(record)
    db.commit()
    logger.info("Stock fundamentals for %s (%s): saved", company.company_id, company.ticker)
    return 1


def sync_lobbying(company: TrackedTechCompany, db) -> int:
    """Sync lobbying disclosure filings from Senate LDA."""
    # Use the usaspending_recipient_name as-is for LDA client_name lookup
    # (these are typically uppercase corporate names like 'APPLE INC.')
    client_name = company.usaspending_recipient_name or company.display_name
    filings = fetch_lobbying_filings(client_name)
    inserted = 0
    for f in filings:
        exists = db.query(LobbyingRecord).filter_by(dedupe_hash=f["dedupe_hash"]).first()
        if exists:
            continue

        record = LobbyingRecord(
            company_id=company.company_id,
            filing_uuid=f.get("filing_uuid"),
            filing_year=f.get("filing_year"),
            filing_period=f.get("filing_period"),
            income=f.get("income"),
            expenses=f.get("expenses"),
            registrant_name=f.get("registrant_name"),
            client_name=f.get("client_name"),
            lobbying_issues=f.get("lobbying_issues"),
            government_entities=f.get("government_entities"),
            specific_issues=f.get("specific_issues"),
            dedupe_hash=f["dedupe_hash"],
        )
        db.add(record)
        inserted += 1
        if inserted % BATCH_SIZE == 0:
            db.commit()

    if inserted % BATCH_SIZE != 0:
        db.commit()
    logger.info("Lobbying for %s: %d new of %d total", company.company_id, inserted, len(filings))
    return inserted


def sync_ftc_enforcement(company: TrackedTechCompany, db) -> int:
    """Sync FTC/DOJ enforcement actions from curated data + scraping."""
    inserted = 0
    seen_hashes = set()

    # 1. Load curated seed data first
    curated = get_curated_enforcement_actions(company.company_id)
    for a in curated:
        h = a["dedupe_hash"]
        if h in seen_hashes:
            continue
        exists = db.query(FTCEnforcement).filter_by(dedupe_hash=h).first()
        if exists:
            seen_hashes.add(h)
            continue

        record = FTCEnforcement(
            company_id=company.company_id,
            case_title=a["case_title"],
            case_date=_parse_date(a.get("case_date")),
            case_url=a.get("case_url"),
            enforcement_type=a.get("enforcement_type"),
            penalty_amount=a.get("penalty_amount"),
            description=a.get("description"),
            source=a.get("source"),
            dedupe_hash=h,
        )
        db.add(record)
        seen_hashes.add(h)
        inserted += 1

    # Commit curated before scraping to avoid unique constraint issues
    if inserted:
        db.commit()

    # 2. Scrape FTC Legal Library for additional cases
    search_name = company.display_name.split(",")[0].strip()
    scraped = fetch_ftc_cases(search_name)
    scraped_inserted = 0
    for s in scraped:
        h = s["dedupe_hash"]
        if h in seen_hashes:
            continue
        exists = db.query(FTCEnforcement).filter_by(dedupe_hash=h).first()
        if exists:
            seen_hashes.add(h)
            continue

        record = FTCEnforcement(
            company_id=company.company_id,
            case_title=s["case_title"],
            case_date=_parse_date(s.get("case_date")),
            case_url=s.get("case_url"),
            enforcement_type=s.get("enforcement_type"),
            penalty_amount=s.get("penalty_amount"),
            description=s.get("description"),
            source="FTC",
            dedupe_hash=h,
        )
        db.add(record)
        seen_hashes.add(h)
        scraped_inserted += 1

    if scraped_inserted:
        db.commit()
    inserted += scraped_inserted
    logger.info("FTC enforcement for %s: %d new (%d curated + %d scraped)",
                company.company_id, inserted, len(curated), len(scraped))
    return inserted


def sync_all(
    company_id: str = None,
    skip_sec: bool = False,
    skip_patents: bool = False,
    skip_contracts: bool = False,
    skip_stocks: bool = False,
    skip_lobbying: bool = False,
    skip_ftc: bool = False,
    dry_run: bool = False,
    fail_on_error: bool = False,
    contract_start_date: str | None = None,
    contract_end_date: str | None = None,
):
    """Run full sync for all (or one) tracked tech companies."""
    if dry_run and not (skip_sec and skip_patents and skip_stocks and skip_lobbying and skip_ftc):
        raise ValueError("--dry-run is currently supported for contract-only syncs")

    db = SessionLocal()
    try:
        query = db.query(TrackedTechCompany).filter(TrackedTechCompany.is_active == 1)
        if company_id:
            query = query.filter(TrackedTechCompany.company_id == company_id)

        companies = query.all()
        logger.info("Syncing %d tech company(ies)...", len(companies))

        totals = {"sec_filings": 0, "patents": 0, "contracts": 0, "stocks": 0, "lobbying": 0, "ftc": 0}
        failures = []

        for company in companies:
            cid = company.company_id
            logger.info("--- %s (%s) ---", company.display_name, cid)
            try:
                if not skip_sec:
                    totals["sec_filings"] += sync_sec_filings(company, db)

                if not skip_patents:
                    totals["patents"] += sync_patents(company, db)

                if not skip_contracts:
                    totals["contracts"] += sync_government_contracts(
                        company,
                        db,
                        dry_run=dry_run,
                        contract_start_date=contract_start_date,
                        contract_end_date=contract_end_date,
                    )

                if not skip_stocks:
                    totals["stocks"] += sync_stock_fundamentals(company, db)

                if not skip_lobbying:
                    totals["lobbying"] += sync_lobbying(company, db)

                if not skip_ftc:
                    totals["ftc"] += sync_ftc_enforcement(company, db)

                # Update scheduling state
                if dry_run:
                    db.rollback()
                else:
                    company.needs_ingest = 0
                    company.last_full_refresh_at = datetime.now(timezone.utc)
                    db.commit()
            except Exception as e:
                logger.error("FAILED %s: %s", cid, e, exc_info=True)
                db.rollback()
                failures.append((cid, e))

        logger.info("=== TECH SYNC COMPLETE ===")
        for k, v in totals.items():
            logger.info("New %s: %d", k, v)
        if failures and fail_on_error:
            failed_ids = ", ".join(cid for cid, _error in failures)
            raise RuntimeError(f"Tech sync failed for: {failed_ids}") from failures[0][1]

    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync tech sector data")
    parser.add_argument("--company-id", type=str, help="Sync a single company")
    parser.add_argument("--skip-sec", action="store_true", help="Skip SEC EDGAR filings")
    parser.add_argument("--skip-patents", action="store_true", help="Skip USPTO patents")
    parser.add_argument("--skip-contracts", action="store_true", help="Skip USASpending contracts")
    parser.add_argument("--skip-stocks", action="store_true", help="Skip Alpha Vantage stock fundamentals")
    parser.add_argument("--skip-lobbying", action="store_true", help="Skip Senate LDA lobbying data")
    parser.add_argument("--skip-ftc", action="store_true", help="Skip FTC/DOJ enforcement actions")
    parser.add_argument("--dry-run", action="store_true", help="Fetch and validate contracts without writing")
    parser.add_argument("--fail-on-error", action="store_true", help="Exit non-zero if any company sync fails")
    parser.add_argument("--contract-start-date", help="Limit contract sync to YYYY-MM-DD (requires end date)")
    parser.add_argument("--contract-end-date", help="Limit contract sync to YYYY-MM-DD (requires start date)")
    args = parser.parse_args()

    sync_all(
        company_id=args.company_id,
        skip_sec=args.skip_sec,
        skip_patents=args.skip_patents,
        skip_contracts=args.skip_contracts,
        skip_stocks=args.skip_stocks,
        skip_lobbying=args.skip_lobbying,
        skip_ftc=args.skip_ftc,
        dry_run=args.dry_run,
        fail_on_error=args.fail_on_error,
        contract_start_date=args.contract_start_date,
        contract_end_date=args.contract_end_date,
    )
