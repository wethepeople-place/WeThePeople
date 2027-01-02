"""Recheck reviewed defense recipients without modifying direct contracts."""
import argparse
import datetime as dt
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time

import requests

BASE = "https://api.usaspending.gov/api/v2"
RECIPIENTS = {
    "UU8DK5J7DXF9": "NAMMO RAUFOSS AS",
    "FVVCJU7HNKH9": "NAMMO SWEDEN AKTIEBOLAG",
    "V7SFBMQGMPD1": "NAMMO VANASVERKEN AB",
    "HFCJXGZJMZB4": "NAMMO ENERGETICS INDIAN HEAD INC",
    "Q5KZMMGXX6P7": "NAMMO BAKELITTFABRIKKEN AS",
}
PARENTS = {"E3UWY7DXKP75", "NESMPT3TAWD7", "PKAULLVDMVQ4"}
# Use a fixed start for each reviewed cohort. Parent relationships can vary by award.
COHORTS = {
    "nammo": ("NAMMO AS", PARENTS, RECIPIENTS, "2007-10-01"),
    "kratos": ("KRATOS DEFENSE & SECURITY SOLUTIONS, INC.", {"V1Q4EJF67641"}, {
        "PL89EHJU9KE4": "KRATOS MICROWAVE, INC.",
        "K6U1KDXWBP11": "KRATOS MICROWAVE, INC.",
        "EL87FVGWGUL3": "KRATOS S1, INC.",
        "M7X3M2FNEPM7": "KRATOS SPACE & MISSILE DEFENSE SYSTEMS, INC.",
    }, "2026-01-01"),
    "parsons": ("PARSONS CORPORATION", {"FFCMDLMXRK49"}, {
        "CFKVXZJ329K7": "BLACKHORSE, A PARSONS LLC",
        "HJ8PBEJHM4P3": "PARSONS TECHNICAL SERVICES INC",
    }, "2026-01-01"),
}
FIELDS = ["Award ID", "Recipient Name", "Recipient UEI", "Award Amount", "Start Date", "Awarding Agency"]


def request(session, path, **kwargs):
    for attempt in range(3):
        time.sleep((0.6, 3, 10)[attempt])
        try:
            response = session.request("POST" if kwargs else "GET", BASE + path, timeout=45, **kwargs)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            if attempt == 2 or (exc.response is not None and exc.response.status_code < 500):
                raise


def verify(row, detail, company="nammo"):
    name, parents, recipients, _ = COHORTS[company]
    uei = row["Recipient UEI"]
    key = row["generated_internal_id"]
    owner = detail["recipient"]
    parent = owner["parent_recipient_uei"]
    amount = row["Award Amount"]
    if (detail["generated_unique_award_id"] != key or detail["piid"] != row["Award ID"]
            or detail["type"] not in ("A", "B", "C", "D")
            or owner["recipient_uei"] != uei or owner["recipient_name"] != recipients[uei]
            or row["Recipient Name"] != recipients[uei]
            or owner["parent_recipient_name"] != name or parent not in parents
            or not math.isfinite(amount) or amount != detail["total_obligation"]
            or not row["Awarding Agency"] or not row["Award ID"]):
        raise ValueError(f"Review recipient, parent or amount for {key}")
    return dict(id=key, number=row["Award ID"], date=dt.date.fromisoformat(row["Start Date"]).isoformat(),
                agency=row["Awarding Agency"], amount=amount, parentUei=parent)


def refresh(session, today, company="nammo"):
    name, parents, recipients, start = COHORTS[company]
    groups = {uei: dict(name=name, uei=uei, awards=[]) for uei, name in recipients.items()}
    filters = dict(recipient_search_text=sorted(set(recipients.values())), award_type_codes=list("ABCD"),
                   time_period=[dict(start_date=start, end_date=today)])
    seen = set()
    for page in range(1, 11):
        result = request(session, "/search/spending_by_award/", json=dict(
            filters=filters, fields=FIELDS, limit=100, page=page, sort="Start Date", order="desc"))
        for row in result["results"]:
            uei = row["Recipient UEI"]
            if uei not in groups:
                continue
            key = row["generated_internal_id"]
            if not re.fullmatch(r"CONT_AWD_[A-Za-z0-9_.-]+", key) or key in seen:
                raise ValueError("Invalid or duplicate award identifier")
            seen.add(key)
            detail = request(session, f"/awards/{key}/")
            owner = detail["recipient"]
            # Some recipients filed under a different parent in earlier years.
            if (owner["parent_recipient_uei"] not in parents
                    and owner["parent_recipient_name"] != name):
                continue
            groups[uei]["awards"].append(verify(row, detail, company))
        if result["page_metadata"]["hasNext"] is False:
            return dict(reviewed=today, groups=list(groups.values()))
    raise ValueError("Incomplete pagination")


def publish(data, destination, baseline):
    def ids(snapshot):
        return {a["id"] for g in snapshot["groups"] for a in g["awards"]}
    current = ids(data)
    for source in [baseline, destination] if destination.exists() else [baseline]:
        if not ids(json.loads(source.read_text(encoding="utf-8"))) <= current:
            raise ValueError("Missing prior awards, retaining last verified file")
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False, mode="w") as out:
        json.dump(data, out, allow_nan=False)
    os.chmod(out.name, 0o644)
    os.replace(out.name, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("--company", choices=COHORTS, default="nammo")
    args = parser.parse_args()
    with requests.Session() as client:
        data = refresh(client, dt.datetime.now(dt.timezone.utc).date().isoformat(), args.company)
    publish(data, args.destination, args.baseline)
    print("Verified subsidiary awards", sum(len(g["awards"]) for g in data["groups"]))

