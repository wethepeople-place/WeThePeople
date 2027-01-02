"""Import recent new prime awards for unambiguous configured recipients."""
import argparse
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import date, timedelta

import requests

from connectors.usaspending import USASPENDING_BASE, _compute_hash, _normalize_name, _parse_date, _safe_float


def recipients(db):
    index = defaultdict(list)
    for sector in "defense tech health transportation energy chemical telecom agriculture education".split():
        table = "tracked_companies" if sector == "health" else f"tracked_{sector}_companies"
        dest = "government_contracts" if sector == "tech" else f"{sector}_government_contracts"
        if "usaspending_recipient_name" not in {r[1] for r in db.execute(f"PRAGMA table_info({table})")}:
            continue
        for company, query in db.execute(f"SELECT company_id,usaspending_recipient_name FROM {table} WHERE is_active=1"):
            name = _normalize_name(query)
            if len(name) >= 8 and " " in name:
                index[name].append((dest, company, query))
    return {k: v[0] for k, v in index.items() if len(v) == 1}


def awards(names, since, today):
    payload = {
        "filters": {"recipient_search_text": names, "award_type_codes": list("ABCD"),
                    "time_period": [{"start_date": str(since), "end_date": str(today)}]},
        "fields": ["Award ID", "Award Amount", "Awarding Agency", "Description", "Start Date",
                   "End Date", "Award Type", "Recipient Name"],
        "sort": "Start Date", "order": "desc", "limit": 100,
    }
    for page in range(1, 51):
        time.sleep(1)
        response = requests.post(f"{USASPENDING_BASE}/search/spending_by_award/",
                                 json=dict(payload, page=page), timeout=45)
        response.raise_for_status()
        data = response.json()
        for item in data["results"]:
            start = _parse_date(item.get("Start Date"))
            if start and start < str(since):
                return
            if start and start <= str(today):
                yield item
        if not data["page_metadata"]["hasNext"]:
            return
    raise RuntimeError("Incomplete award window")


def fetch_batch(names, since, today):
    try:
        return list(awards(names, since, today))
    except (requests.Timeout, RuntimeError):
        if len(names) == 1:
            raise
        mid = len(names) // 2
        return fetch_batch(names[:mid], since, today) + fetch_batch(names[mid:], since, today)


def save(db, index, item, apply):
    target = index.get(_normalize_name(item.get("Recipient Name")))
    if not target:
        return "unmatched"
    table, company, _ = target
    uid = item["Award ID"]
    amount = _safe_float(item["Award Amount"])
    if not uid or not item.get("Awarding Agency") or amount is None:
        return "incomplete"
    old = db.execute(f"SELECT company_id FROM {table} WHERE award_id=? OR dedupe_hash=?",
                     (uid, _compute_hash(uid))).fetchone()
    if old:
        return "existing" if old[0] == company else "ownership_review"
    if apply:
        db.execute(f"""INSERT INTO {table}
          (company_id, award_id, award_amount, awarding_agency, description, start_date, end_date,
           contract_type, dedupe_hash) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (company, uid, amount, item["Awarding Agency"], (item.get("Description") or "")[:500],
                    _parse_date(item["Start Date"]), _parse_date(item.get("End Date")),
                    item.get("Award Type"), _compute_hash(uid)))
    return "new"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--days", type=int, default=40)
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    index = recipients(db)
    keys = list(index)
    print("recipients", len(keys))
    today = date.today()
    totals = Counter()
    for i in range(0, len(keys), 8):
        batch = {k: index[k] for k in keys[i:i+8]}
        try:
            items = fetch_batch([v[2] for v in batch.values()], today - timedelta(days=args.days), today)
            with db:
                totals.update(save(db, batch, item, args.apply) for item in items)
        except (requests.RequestException, RuntimeError) as error:
            totals["errors"] += 1
            print(i, type(error).__name__, getattr(getattr(error, "response", None), "status_code", None))
            if totals["errors"] >= 3:
                break
        print(i, dict(totals))
    return int(bool(totals["errors"] or not keys))


if __name__ == "__main__":
    raise SystemExit(main())
