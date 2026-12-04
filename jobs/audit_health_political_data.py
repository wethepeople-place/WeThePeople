"""Audit health-company lobbying and contract coverage.

This job is intentionally read-only. It reports source coverage, flags
lobbying client names that do not match a company's strict alias set, and can
scope the report to the same deterministic batches used by the production
backfill workflow.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter

from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.health_sources import client_matches_alias, get_source_aliases
from models.health_models import (
    HealthGovernmentContract,
    HealthLobbyingRecord,
    TrackedCompany,
)


def build_report(session, company_ids: list[str] | None = None) -> dict:
    query = session.query(TrackedCompany).filter_by(is_active=1)
    if company_ids:
        query = query.filter(TrackedCompany.company_id.in_(company_ids))
    companies = query.order_by(TrackedCompany.company_id).all()

    rows = []
    totals = Counter()
    for company in companies:
        lobbying_rows = session.query(HealthLobbyingRecord).filter_by(
            company_id=company.company_id
        ).all()
        contract_count = session.query(func.count(HealthGovernmentContract.id)).filter_by(
            company_id=company.company_id
        ).scalar() or 0
        aliases = get_source_aliases(
            company.company_id,
            "lobbying",
            company.display_name,
        )
        invalid_clients = sorted({
            row.client_name
            for row in lobbying_rows
            if row.client_name and not client_matches_alias(row.client_name, aliases)
        })
        rows.append({
            "company_id": company.company_id,
            "display_name": company.display_name,
            "contracts": int(contract_count),
            "lobbying": len(lobbying_rows),
            "invalid_lobbying_clients": invalid_clients,
        })
        totals["companies"] += 1
        totals["contracts"] += int(contract_count)
        totals["lobbying"] += len(lobbying_rows)
        totals["companies_with_contracts"] += int(contract_count > 0)
        totals["companies_with_lobbying"] += int(bool(lobbying_rows))
        totals["companies_with_invalid_lobbying"] += int(bool(invalid_clients))

    return {"summary": dict(totals), "companies": rows}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--company", action="append", dest="companies")
    parser.add_argument("--batch-start", type=int, default=0)
    parser.add_argument("--batch-size", type=int, default=0)
    parser.add_argument("--fail-on-invalid-lobbying", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.batch_start < 0 or args.batch_size < 0:
        raise SystemExit("batch values must be non-negative")

    engine = create_engine(os.getenv("DATABASE_URL", "sqlite:///wethepeople.db"))
    session = sessionmaker(bind=engine)()
    try:
        company_ids = args.companies
        if not company_ids and args.batch_size:
            company_ids = [
                row[0]
                for row in session.query(TrackedCompany.company_id)
                .filter_by(is_active=1)
                .order_by(TrackedCompany.company_id)
                .offset(args.batch_start)
                .limit(args.batch_size)
                .all()
            ]
        report = build_report(session, company_ids)
        print(json.dumps(report, indent=2, sort_keys=True))
        if args.fail_on_invalid_lobbying and report["summary"].get(
            "companies_with_invalid_lobbying", 0
        ):
            raise SystemExit("Unrelated lobbying clients remain")
    finally:
        session.close()


if __name__ == "__main__":
    main()
