"""Collect recent Senate filings once across all directories, using exact legal names."""
import argparse
import re
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import date, timedelta
from uuid import UUID

import requests

from connectors.senate_lda import LDA_BASE, POLITE_DELAY, _compute_hash, _safe_float


def key(name):
    return " ".join(re.findall(r"[a-z0-9]+", name.casefold().replace("&", " and ")))


def directory(db):
    index = defaultdict(set)
    for sector in "finance health tech energy telecom transportation agriculture education defense chemical".split():
        table = {"finance": "tracked_institutions", "health": "tracked_companies"}.get(
            sector, f"tracked_{sector}_companies")
        dest = "lobbying_records" if sector == "tech" else f"{sector}_lobbying_records"
        field = "institution_id" if sector == "finance" else "company_id"
        for company, name in db.execute(f"SELECT {field},display_name FROM {table} WHERE is_active=1"):
            if len(key(name)) >= 5:
                index[key(name)].add((dest, field, company))
    return index


def parse(f):
    uid = str(UUID(f["filing_uuid"]))
    activities = f.get("lobbying_activities") or []
    issues = {a["general_issue_code_display"] for a in activities if a.get("general_issue_code_display")}
    agencies = {e["name"] for a in activities for e in a.get("government_entities") or [] if e.get("name")}
    details = [a["description"].strip() for a in activities if (a.get("description") or "").strip()]
    return dict(filing_uuid=uid, filing_year=int(f["filing_year"]), filing_period=f.get("filing_period_display"),
                income=_safe_float(f.get("income")), expenses=_safe_float(f.get("expenses")),
                client_name=f["client"]["name"], registrant_name=(f.get("registrant") or {}).get("name"),
                lobbying_issues=", ".join(sorted(issues)) or None,
                government_entities=" | ".join(sorted(agencies)) or None,
                specific_issues=" || ".join(details) or None, dedupe_hash=_compute_hash(uid))


def save(db, index, filing, apply):
    matches = index.get(key((filing.get("client") or {}).get("name") or ""), ())
    if len(matches) != 1:
        return "unmatched"
    table, field, company = next(iter(matches))
    row = parse(filing)
    if db.execute(f"SELECT 1 FROM {table} WHERE filing_uuid=? OR dedupe_hash=?",
                  (row["filing_uuid"], row["dedupe_hash"])).fetchone():
        return "existing"
    if apply:
        row[field] = company
        db.execute(f"INSERT INTO {table} ({','.join(row)}) VALUES ({','.join(':'+k for k in row)})", row)
    return "new"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--days", type=int, default=3)
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    index = directory(db)
    totals = Counter()
    since = date.today() - timedelta(days=args.days)
    for page in range(1, 361):
        time.sleep(POLITE_DELAY)
        result = requests.get(LDA_BASE, params={"filing_dt_posted_after": str(since),
                              "ordering": "-dt_posted", "page": page}, timeout=40)
        result.raise_for_status()
        data = result.json()
        with db:
            for filing in data["results"]:
                if date.fromisoformat(filing["dt_posted"][:10]) < since:
                    raise ValueError("LDA ignored date filter")
                totals[save(db, index, filing, args.apply)] += 1
        if page == 1 or page % 10 == 0:
            print(page, data["count"], dict(totals))
        if not data["next"]:
            print("apply", args.apply, dict(totals))
            return
    raise RuntimeError("LDA window incomplete, run smaller windows")


if __name__ == "__main__":
    main()
