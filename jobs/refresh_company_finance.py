"""Refresh verified FDIC bank subsidiaries and Federal Reserve feeds on SQLite."""
import argparse
import csv
import datetime as dt
import json
import math
import sqlite3
import time

import requests

from connectors.fdic_bankfind import _compute_hash
from connectors.fed_press import fetch_press_releases
from connectors.fred import TRACKED_SERIES

# Historic certificate, verified certificate and expected FDIC reporting entity.
BANKS = {
    "jpmorgan": (628, 628, "JPMORGAN CHASE BANK NA"),
    "bank-of-america": (3510, 3510, "BANK OF AMERICA NA"),
    "citigroup": (7213, 7213, "CITIBANK NATIONAL ASSN"),
    "wells-fargo": (3511, 3511, "WELLS FARGO BANK NA"),
    "goldman-sachs": (33124, 33124, "GOLDMAN SACHS BANK USA"),
    "morgan-stanley": (32992, 32992, "MORGAN STANLEY BANK NA"),
    "us-bancorp": (6548, 6548, "U S BANK NATIONAL ASSN"),
    "truist": (9846, 9846, "TRUIST BANK"),
    "pnc-financial": (6384, 6384, "PNC BANK NATIONAL ASSN"),
    "capital-one": (33954, 4297, "CAPITAL ONE NATIONAL ASSN"),
    "td-bank": (17529, 18409, "TD BANK NATIONAL ASSN"),
    "bny-mellon": (542, 639, "BANK OF NEW YORK MELLON"),
    "state-street": (14, 14, "STATE STREET BANK&TRUST CO"),
    "charles-schwab": (57450, 57450, "CHARLES SCHWAB BANK SSB"),
    "hsbc-us": (413, 57890, "HSBC BANK USA NATIONAL ASSN"),
    "citizens-financial": (21029, 57957, "CITIZENS BANK NATIONAL ASSN"),
    "fifth-third": (6672, 6672, "FIFTH THIRD BANK NA"),
    "mandt": (501, 588, "MANUFACTURERS&TRADERS TR CO"),
    "keycorp": (17394, 17534, "KEYBANK NATIONAL ASSN"),
    "regions-financial": (233, 12368, "REGIONS BANK"),
    "huntington-bancshares": (7745, 6560, "HUNTINGTON NATIONAL BANK"),
    "northern-trust": (10635, 913, "NORTHERN TRUST CO"),
    "ally-financial": (57803, 57803, "ALLY BANK"),
    "comerica": (25576, 983, "COMERICA BANK"),
    "zions-bancorp": (2270, 2270, "ZIONS BCORP N A"),
    "synchrony": (27314, 27314, "SYNCHRONY BANK"),
    "discover": (30810, 5649, "DISCOVER BANK"),
    "first-republic": (11063, 11063, "FIRST-CITIZENS BANK&TRUST CO"),
}


def financial(slug, row):
    _, cert, name = BANKS[slug]
    if row["CERT"] != cert or row["NAME"] != name:
        return None
    date = dt.datetime.strptime(row["REPDTE"], "%Y%m%d").date().isoformat()
    amounts = [None if row.get(k) is None else float(row[k])*1000
               for k in ("ASSET", "DEP", "NETINC", "LNLSNET")]
    if not amounts[0] or amounts[0] < 0:
        return None
    return (slug, date, *amounts, row.get("ROA"), row.get("ROE"),
            _compute_hash(str(cert), row["REPDTE"]), json.dumps(row))


def collect(source):
    if source == "press":
        return [(r["title"], r["link"], r["published_at"].isoformat(" "), r["category"],
                 r["summary"], r["dedupe_hash"]) for r in fetch_press_releases()
                if r["link"].startswith("https://www.federalreserve.gov/") and r["published_at"]]
    if source in BANKS:
        cert = BANKS[source][1]
        r = requests.get("https://api.fdic.gov/banks/financials", timeout=20, params={
            "filters": f"CERT:{cert}", "fields": "CERT,NAME,REPDTE,ASSET,DEP,NETINC,LNLSNET,ROA,ROE",
            "limit": 40, "sort_by": "REPDTE", "sort_order": "DESC"})
        r.raise_for_status()
        return [v for item in r.json()["data"] if (v := financial(source, item["data"]))]
    r = requests.get("https://fred.stlouisfed.org/graph/fredgraph.csv", params={"id": source}, timeout=25)
    r.raise_for_status()
    rows = []
    for row in csv.DictReader(r.content.decode("utf-8-sig").splitlines()):
        day = dt.date.fromisoformat(row["observation_date"])
        if day.year < 2015 or row[source] in ("", "."):
            continue
        value = float(row[source])
        if math.isfinite(value):
            rows.append((source, TRACKED_SERIES[source], str(day), value, _compute_hash(source, str(day))))
    return rows


def store(db, source, rows):
    with db:
        if source in BANKS:
            old, cert, _ = BANKS[source]
            current = db.execute("select fdic_cert from tracked_institutions where institution_id=?",
                                 (source,)).fetchone()
            if not current or int(current[0]) not in (old, cert):
                raise ValueError("unexpected certificate")
            if int(current[0]) != cert:
                db.execute("update tracked_institutions set fdic_cert=? where institution_id=?",
                           (str(cert), source))
            db.executemany("""insert into fdic_financials(institution_id,report_date,total_assets,
                total_deposits,net_income,net_loans,roa,roe,dedupe_hash,metadata_json)
                values(?,?,?,?,?,?,?,?,?,?) on conflict(dedupe_hash) do nothing""", rows)
        elif source == "press":
            db.executemany("""insert into fed_press_releases(institution_id,title,link,published_at,
                category,summary,dedupe_hash) values('federal-reserve',?,?,?,?,?,?)
                on conflict(link) do nothing""", rows)
        else:
            db.executemany("""insert into fred_observations(institution_id,series_id,series_title,
                observation_date,value,dedupe_hash) values('federal-reserve',?,?,?,?,?)
                on conflict(dedupe_hash) do update set value=excluded.value where value!=excluded.value""", rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    mode = "rw" if args.apply else "ro"
    db = sqlite3.connect(f"file:{args.database}?mode={mode}", uri=True, timeout=15)
    db.execute("pragma foreign_keys=on")
    errors = []
    for source in ["press", *BANKS, *TRACKED_SERIES]:
        time.sleep(.55)
        try:
            records = collect(source)
            if not records:
                raise ValueError("no validated data")
            if args.apply:
                store(db, source, records)
            print(source, len(records), records[0][:3] if source in BANKS else "")
        except (requests.RequestException, KeyError, ValueError) as exc:
            print(source, str(exc)[:140])
            errors.append(source)
    print("changes", db.total_changes, "failed", errors)
    raise SystemExit(bool(errors))
