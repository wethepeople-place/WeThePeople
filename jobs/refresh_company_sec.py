"""Incremental EDGAR import for the InterServer SQLite database."""
import argparse
import datetime as dt
import json
import pathlib
import re
import sqlite3
import time

import requests

from connectors.sec_edgar import HEADERS, SUBMISSIONS_BASE, extract_filings

SECTORS = "finance health tech energy defense transportation agriculture chemical education telecom".split()


def entities(db):
    for sector in SECTORS:
        tracked = {"finance": "tracked_institutions", "health": "tracked_companies"}.get(
            sector, f"tracked_{sector}_companies")
        key = "institution_id" if sector == "finance" else "company_id"
        table = "sec_filings" if sector == "finance" else f"sec_{sector}_filings"
        for slug, cik, ticker in db.execute(
                f"select {key},sec_cik,ticker from {tracked} where is_active=1 and sec_cik is not null"):
            if str(cik).isdigit() and int(cik):
                yield table, key, slug, str(cik).zfill(10), ticker


def download(db, folder, extra=()):
    session = requests.Session()
    session.headers.update(HEADERS)
    failures = 0
    ciks = list(dict.fromkeys(row[3] for row in entities(db)))
    for i, cik in enumerate(dict.fromkeys(ciks + list(extra))):
        path = folder / f"{cik}.json"
        if path.exists() and time.time() - path.stat().st_mtime < 3600:
            continue
        time.sleep(.24)
        try:
            response = session.get(SUBMISSIONS_BASE.format(cik=cik), timeout=15)
            if response.status_code == 404:
                print("unavailable", cik)
                failures += 1
                continue
            if response.status_code in (403, 429):
                raise RuntimeError(f"SEC requested stop {response.status_code}")
            response.raise_for_status()
            data = response.json()
            if int(data["cik"]) != int(cik) or not data.get("filings", {}).get("recent"):
                raise ValueError("invalid submissions")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data))
            tmp.replace(path)
        except (requests.RequestException, KeyError, ValueError) as exc:
            failures += 1
            print("fetch failed", cik, str(exc)[:120], flush=True)
            if failures >= 40:
                raise RuntimeError("Repeated EDGAR failures") from exc
        if i % 50 == 0:
            print("checked", i+1, "of", len(ciks), flush=True)
    return failures


def normalize(ticker):
    return re.sub(r"[^A-Z0-9]", "", (ticker or "").upper())


def refresh(db, folder, write=False):
    today = dt.date.today()
    total = checked = 0
    for table, key, slug, cik, ticker in entities(db):
        path = folder / f"{cik}.json"
        if not path.exists() or time.time() - path.stat().st_mtime > 7200:
            print("missing", slug, cik)
            continue
        data = json.loads(path.read_text())
        if int(data["cik"]) != int(cik) or not normalize(ticker) or normalize(ticker) not in {
                normalize(t) for t in data.get("tickers", [])}:
            print("review", slug, ticker, data.get("name"), data.get("tickers", [])[:3])
            continue
        forms = ["10-K", "10-Q", "8-K", "S-1", "DEF 14A", "6-K", "20-F"]
        if table == "sec_filings":
            forms.extend(["4", "4/A"])
        items = extract_filings(data, form_types=forms, limit=1000)
        existing = {r[0] for r in db.execute(
            f"select accession_number from {table} where {key}=?", (slug,))}
        batch = []
        for item in items:
            acc = item["accession_number"]
            if acc in existing or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", acc):
                continue
            when = dt.date.fromisoformat(item["filing_date"])
            if not today - dt.timedelta(days=120) <= when <= today:
                continue
            batch.append((slug, acc, item["form_type"], when.isoformat(), item["filing_url"],
                          item["index_url"], item["description"], item["dedupe_hash"]))
        checked += 1
        if batch:
            if write:
                before = db.total_changes
                with db:
                    db.executemany(
                        f"insert into {table} ({key},accession_number,form_type,filing_date,"
                        "primary_doc_url,filing_url,description,dedupe_hash) values(?,?,?,?,?,?,?,?) "
                        "on conflict(accession_number) do nothing", batch)
                total += db.total_changes - before
            else:
                total += len(batch)
    print("verified", checked, "inserted" if write else "candidates", total)
    if not checked:
        raise RuntimeError("No verified issuers")
    return total


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("cache", type=pathlib.Path, nargs="?", default=pathlib.Path("/srv/wethepeople/data/company-sync"))
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--cached", action="store_true")
    args = parser.parse_args()
    mode = "rw" if args.apply else "ro"
    conn = sqlite3.connect(f"file:{args.database}?mode={mode}", uri=True, timeout=15)
    conn.execute("pragma foreign_keys=on")
    args.cache.mkdir(exist_ok=True)
    failures = 0 if args.cached else download(conn, args.cache)
    refresh(conn, args.cache, args.apply)
    if failures:
        print("unavailable CIKs", failures)
