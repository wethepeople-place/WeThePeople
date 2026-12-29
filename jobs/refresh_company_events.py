"""Recent openFDA report metadata for reviewed, unambiguous manufacturer labels.

A suspect product in a spontaneous report does not establish causation.
"""
import argparse
import json
import sqlite3
import time
from collections import Counter
from datetime import datetime, timedelta

import requests

from connectors.openfda import _parse_event

FIRMS = {
    "abbvie": "AbbVie Inc.",
    "eli-lilly": "Eli Lilly and Company",
    "biogen": "Biogen Inc.",
    "biomarin": "BioMarin Pharmaceutical Inc.",
    "novartis": "Novartis AG",
    "astrazeneca": "AstraZeneca PLC",
    "sanofi": "Sanofi S.A.",
    "organon": "Organon & Co.",
}

REPORTING_LABELS = {
    "novartis": "Novartis Pharmaceuticals Corporation",
    "astrazeneca": "AstraZeneca Pharmaceuticals LP",
    "sanofi": "Sanofi-Aventis U.S. LLC",
    "organon": "Organon LLC",
}


def candidate(report, firm):
    patient = report.get("patient", {})
    suspects = [drug for drug in patient.get("drug", []) if drug.get("drugcharacterization") in ("1", "3")]
    if len(suspects) != 1 or suspects[0].get("drugcharacterization") != "1":
        return None
    drug = suspects[0]
    if drug.get("openfda", {}).get("manufacturer_name") != [firm] or not drug.get("medicinalproduct"):
        return None
    if not report.get("safetyreportid") or report.get("serious") not in ("1", "2"):
        return None
    row = _parse_event(report)
    row["receive_date"] = datetime.strptime(report["receivedate"], "%Y%m%d").date().isoformat()
    row["drug_name"] = drug["medicinalproduct"]
    row["raw_json"] = json.dumps({"report_id": row["report_id"], "manufacturer": firm,
                                  "source": "openFDA", "characterization": "suspect"})
    return row


def save(db, company, row, apply):
    if not row:
        return "excluded"
    old = db.execute("SELECT company_id FROM fda_adverse_events WHERE report_id=?", (row["report_id"],)).fetchone()
    if old:
        return "existing" if old[0] == company else "conflict"
    if apply:
        db.execute("""INSERT INTO fda_adverse_events
            (company_id,report_id,receive_date,serious,drug_name,reaction,outcome,raw_json,dedupe_hash)
            VALUES (:company_id,:report_id,:receive_date,:serious,:drug_name,:reaction,:outcome,:raw_json,:dedupe_hash)
            """, dict(row, company_id=company))
    return "new"


def query(search, limit, skip=0):
    time.sleep(1)
    response = requests.get("https://api.fda.gov/drug/event.json",
                            params={"search": search, "sort": "receivedate:desc", "limit": limit,
                                    "skip": skip}, timeout=60)
    response.raise_for_status()
    return response.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--days", type=int, default=3)
    parser.add_argument("--company", action="append", choices=FIRMS)
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    names = dict(db.execute("SELECT company_id,display_name FROM tracked_companies WHERE is_active=1"))
    errors = 0
    for company, display_name in FIRMS.items():
        if args.company and company not in args.company:
            continue
        if names.get(company) != display_name:
            raise ValueError("Company mapping changed")
        firm = REPORTING_LABELS.get(company, display_name)
        search = f'patient.drug.openfda.manufacturer_name.exact:"{firm}"'
        latest = query(search, 1)["results"][0]["receivedate"]
        for offset in range(args.days):
            day = datetime.strptime(latest, "%Y%m%d").date() - timedelta(days=offset)
            try:
                window = f"{search} AND receivedate:[{day:%Y%m%d} TO {day:%Y%m%d}]"
                result = query(window, 100)
            except requests.HTTPError as exc:
                if exc.response.status_code == 404 and exc.response.json().get("error", {}).get("code") == "NOT_FOUND":
                    continue
                raise
            total = result["meta"]["results"]["total"]
            reports = result["results"]
            for skip in range(100, min(total, 2000), 100):
                reports.extend(query(window, 100, skip)["results"])
            if len(reports) != total or len({r["safetyreportid"] for r in reports}) != total:
                print(company, day, "incomplete")
                errors += 1
                continue
            rows = [candidate(r, firm) for r in reports]
            if any(r and r["receive_date"] != str(day) for r in rows):
                raise ValueError("Date filter ignored")
            with db:
                counts = Counter(save(db, company, row, args.apply) for row in rows)
            print(company, day, dict(counts))
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
