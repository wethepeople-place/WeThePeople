"""Report technology-company contract and patent source coverage."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

from sqlalchemy import func

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from models.database import SessionLocal
from models.tech_models import GovernmentContract, TechPatent, TrackedTechCompany
from utils.company_source_identities import (
    get_tech_usaspending_identity,
    get_tech_uspto_assignee_patterns,
    is_tech_usaspending_verified_empty,
)


def source_status(count: int, configured: bool, verified_empty: bool = False) -> str:
    if count or verified_empty:
        return "available"
    return "pending_backfill" if configured else "not_configured"


def build_report(company_ids: Optional[Sequence[str]] = None, sector: Optional[str] = None):
    db = SessionLocal()
    try:
        query = db.query(TrackedTechCompany).filter(TrackedTechCompany.is_active == 1)
        if company_ids:
            query = query.filter(TrackedTechCompany.company_id.in_(list(company_ids)))
        if sector:
            query = query.filter(TrackedTechCompany.sector_type == sector)
        companies = query.order_by(TrackedTechCompany.company_id).all()
        ids = [company.company_id for company in companies]
        patent_counts = dict(
            db.query(TechPatent.company_id, func.count(TechPatent.id))
            .filter(TechPatent.company_id.in_(ids))
            .group_by(TechPatent.company_id)
            .all()
        ) if ids else {}
        contract_counts = dict(
            db.query(GovernmentContract.company_id, func.count(GovernmentContract.id))
            .filter(GovernmentContract.company_id.in_(ids))
            .group_by(GovernmentContract.company_id)
            .all()
        ) if ids else {}

        rows = []
        for company in companies:
            patents = patent_counts.get(company.company_id, 0)
            contracts = contract_counts.get(company.company_id, 0)
            patent_configured = bool(get_tech_uspto_assignee_patterns(
                company.company_id, company.uspto_assignee_name
            ))
            contract_configured = bool(get_tech_usaspending_identity(
                company.company_id, company.usaspending_recipient_name
            ))
            rows.append({
                "company_id": company.company_id,
                "display_name": company.display_name,
                "sector_type": company.sector_type,
                "patent_count": patents,
                "patent_status": source_status(patents, patent_configured),
                "contract_count": contracts,
                "contract_status": source_status(
                    contracts,
                    contract_configured,
                    is_tech_usaspending_verified_empty(company.company_id),
                ),
                "last_full_refresh_at": (
                    str(company.last_full_refresh_at) if company.last_full_refresh_at else None
                ),
            })
        return {
            "companies": len(rows),
            "patents": {
                "available": sum(row["patent_status"] == "available" for row in rows),
                "pending_backfill": sum(row["patent_status"] == "pending_backfill" for row in rows),
                "not_configured": sum(row["patent_status"] == "not_configured" for row in rows),
                "records": sum(row["patent_count"] for row in rows),
            },
            "contracts": {
                "available": sum(row["contract_status"] == "available" for row in rows),
                "pending_backfill": sum(row["contract_status"] == "pending_backfill" for row in rows),
                "not_configured": sum(row["contract_status"] == "not_configured" for row in rows),
                "records": sum(row["contract_count"] for row in rows),
            },
            "rows": rows,
        }
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Audit technology source coverage")
    parser.add_argument("--company", action="append", dest="company_ids")
    parser.add_argument("--sector")
    parser.add_argument("--summary-only", action="store_true")
    args = parser.parse_args()
    report = build_report(args.company_ids, args.sector)
    if args.summary_only:
        report = {key: report[key] for key in ("companies", "patents", "contracts")}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

