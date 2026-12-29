"""Bounded, resumable CMS General Payments backfill using reviewed reporting IDs."""
import argparse
import json
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from connectors.cms_payments import (
    CMS_COMPANY_PROFILE_IDS, CMS_QUERY_BASE, GENERAL_PAYMENT_DATASETS, PAGE_SIZE,
    REQUEST_HEADERS, _parse_payment_record,
)

FIELD = "applicable_manufacturer_or_applicable_gpo_making_payment_id"


def fetch(dataset, profile, offset):
    payload = {
        "conditions": [{"resource": "t", "property": FIELD, "value": profile, "operator": "="}],
        "sorts": [{"property": "record_id", "order": "asc"}],
        "limit": PAGE_SIZE, "offset": offset,
    }
    time.sleep(1)
    r = requests.post(f"{CMS_QUERY_BASE}/{dataset}/0", json=payload, headers=REQUEST_HEADERS, timeout=90)
    r.raise_for_status()
    return r.json()


def validate(data, profile, offset, last):
    rows = []
    total = int(data["count"])
    if len(data["results"]) != min(PAGE_SIZE, total - offset):
        raise ValueError("Incomplete CMS page")
    for item in data["results"]:
        row = _parse_payment_record(item)
        if str(item[FIELD]) != profile or int(row["record_id"]) <= last:
            raise ValueError("Unexpected manufacturer or unstable payment ordering")
        if not row["payment_date"] or row["amount"] is None:
            raise ValueError("Missing date or amount")
        last = int(row["record_id"])
        rows.append(row)
    return rows, total, last


def persist(db, company, rows):
    before = db.total_changes
    with db:
        for row in rows:
            db.execute("""
                INSERT INTO cms_payments
                (company_id, record_id, payment_date, amount, payment_nature,
                 physician_name, physician_specialty, state, dedupe_hash)
                VALUES (:company_id,:record_id,:payment_date,:amount,:payment_nature,
                        :physician_name,:physician_specialty,:state,:dedupe_hash)
                ON CONFLICT(record_id) DO NOTHING""", dict(row, company_id=company))
            if db.execute("SELECT company_id FROM cms_payments WHERE record_id=?",
                          (row["record_id"],)).fetchone()[0] != company:
                raise ValueError("Payment attribution conflict")
    return db.total_changes - before


def scheduled_pages(pairs, state, limit, deadline):
    """Fetch up to three independent profiles at once. Only the caller writes."""
    failed = set()
    with ThreadPoolExecutor(max_workers=3) as pool:
        for year, dataset in sorted(GENERAL_PAYMENT_DATASETS.items(), reverse=True):
            while limit > 0 and time.monotonic() < deadline:
                pending = [(c, p) for c, p in pairs if p not in failed
                           and not state.get(dataset + p, {}).get("done")]
                if not pending:
                    break
                pending.sort(key=lambda pair: state.get(dataset + pair[1], {}).get("visited", 0))
                batch = []
                for company, profile in pending[:min(3, limit)]:
                    cursor = state.setdefault(dataset + profile, {})
                    task = pool.submit(fetch, dataset, profile, cursor.get("offset", 0))
                    batch.append((company, profile, cursor, task))
                for company, profile, cursor, task in batch:
                    before = cursor.get("offset", 0)
                    yield year, company, profile, cursor, task
                    limit -= 1
                    if not cursor.get("done") and cursor.get("offset", 0) == before:
                        failed.add(profile)
            if failed or limit <= 0 or time.monotonic() >= deadline:
                break


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--pages", type=int, default=300)
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    path = args.database.parent / "company-sync" / "cms-progress.json"
    state = json.loads(path.read_text()) if path.exists() else {}
    active = {r[0] for r in db.execute("SELECT company_id FROM tracked_companies WHERE is_active=1")}
    pairs = [(c, p) for c, profiles in CMS_COMPANY_PROFILE_IDS.items() if c in active for p in profiles]
    if len(set(p for c, p in pairs)) != len(pairs):
        raise ValueError("Duplicate CMS mapping")
    deadline = time.monotonic() + 2300
    errors = inserted = pages = 0
    from contextlib import closing
    with closing(scheduled_pages(pairs, state, args.pages, deadline)) as batch:
        for year, company, profile, cursor, task in batch:
            offset = cursor.get("offset", 0)
            try:
                data = task.result()
                rows, total, last = validate(data, profile, offset, cursor.get("last", 0))
                if any(r["payment_date"][:4] != str(year) for r in rows):
                    raise ValueError("Payment outside requested year")
                n = persist(db, company, rows) if args.apply else 0
                inserted += n
                offset += len(rows)
                cursor.update(offset=offset, last=last, total=total, done=offset == total)
                print(year, company, profile, offset, total, n)
            except (requests.RequestException, KeyError, ValueError) as error:
                print(company, profile, type(error).__name__)
                errors += 1
            cursor["visited"] = time.time()
            if args.apply:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps(state))
                tmp.replace(path)
            pages += 1
            if pages >= args.pages or time.monotonic() >= deadline or errors >= 4:
                break
    print("pages", pages, "inserted", inserted, "errors", errors)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
