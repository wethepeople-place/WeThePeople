"""Refresh public registry metadata for exact lead sponsors only."""
import argparse
import re
import sqlite3
import time
from collections import Counter
from datetime import date, timedelta

import requests

from connectors.clinicaltrials import CT_BASE, _parse_study


def studies(sponsor, since):
    params = {
        "query.lead": sponsor,
        "filter.advanced": f"AREA[LastUpdatePostDate]RANGE[{since}, MAX]",
        "fields": "NCTId,BriefTitle,OverallStatus,StartDate,LeadSponsorName,Phase,Condition,InterventionName,EnrollmentCount",
        "pageSize": 500,
    }
    seen = set()
    while True:
        time.sleep(0.8)
        response = requests.get(CT_BASE, params=params, timeout=45)
        response.raise_for_status()
        page = response.json()
        yield from page["studies"]
        token = page.get("nextPageToken")
        if not token:
            return
        if token in seen:
            raise ValueError("Repeated registry cursor")
        seen.add(token)
        params["pageToken"] = token


def refresh(db, company, sponsor, study, apply):
    lead = study["protocolSection"]["sponsorCollaboratorsModule"]["leadSponsor"]["name"]
    if lead.strip().casefold() != sponsor.strip().casefold():
        return "other_lead"
    row = _parse_study(study)
    identity = row["nct_id"]
    if not re.fullmatch(r"NCT\d{8}", identity) or not row["title"]:
        raise ValueError("Missing registry identity")
    try:
        row["start_date"] = date.fromisoformat(row["start_date"] or "").isoformat()
    except ValueError:
        row["start_date"] = None  # Never invent a day for month-only dates.
    old = db.execute("SELECT company_id,overall_status,enrollment FROM clinical_trials WHERE nct_id=?",
                     (identity,)).fetchone()
    if old:
        if old[0] != company:
            return "ownership_review"
        status = row["overall_status"] or old[1]
        count = row["enrollment"] if row["enrollment"] is not None else old[2]
        if (status, count) == old[1:]:
            return "unchanged"
        if apply:
            db.execute("UPDATE clinical_trials SET overall_status=?, enrollment=? WHERE nct_id=? AND company_id=?",
                       (status, count, identity, company))
        return "updated"
    if apply:
        row["company_id"] = company
        db.execute(f"INSERT INTO clinical_trials ({','.join(row)}) VALUES ({','.join(':'+k for k in row)})", row)
    return "new"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    totals = Counter()
    since = date.today() - timedelta(days=40)
    for company, sponsor in db.execute(
        "SELECT company_id,ct_sponsor_name FROM tracked_companies WHERE is_active=1 AND ct_sponsor_name<>''"
    ).fetchall():
        try:
            records = list(studies(sponsor, since))
            with db:
                counts = Counter(refresh(db, company, sponsor, s, args.apply) for s in records)
            totals.update(counts)
            print(company, dict(counts))
        except (requests.RequestException, KeyError, ValueError) as error:
            totals["errors"] += 1
            print(company, type(error).__name__)
    print("apply", args.apply, dict(totals))
    return int(bool(totals["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())
