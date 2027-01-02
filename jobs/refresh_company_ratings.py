"""Refresh one model year of NHTSA ratings per run, keeping vehicle variants distinct."""
import argparse
import datetime as dt
import sqlite3
import time
from urllib.parse import quote

import requests

from connectors.nhtsa import _compute_hash

if __package__:
    from .refresh_company_vehicles import MAKES
else:
    from refresh_company_vehicles import MAKES


def stars(value):
    return int(value) if str(value) in ("1", "2", "3", "4", "5") else None


def variants(fetch, year, make, only_model=None):
    base = f"modelyear/{year}/make/{make}"
    seen = set()
    for model in fetch(base):
        if model.get("Make", "").upper() != make or int(model["ModelYear"]) != year:
            continue
        if only_model and model["Model"] != only_model:
            continue
        # NHTSA routes model names with a literal slash and rejects %2F.
        name = model["Model"]
        if any(segment in (".", "..") for segment in name.split("/")):
            raise ValueError("Invalid model path")
        items = [model] if model.get("VehicleId") else fetch(base + "/model/" + quote(name, safe="/"))
        for item in items:
            vid = int(item.get("VehicleId") or 0)
            if vid <= 0 or vid in seen:
                continue
            seen.add(vid)
            for detail in fetch(f"VehicleId/{vid}"):
                ratings = [stars(detail.get(key)) for key in (
                    "OverallRating", "OverallFrontCrashRating", "OverallSideCrashRating", "RolloverRating")]
                if not any(ratings):
                    continue
                label = item.get("VehicleDescription") or model["Model"]
                yield (MAKES[make], str(vid), make, label, year, *ratings, _compute_hash("NCAP", str(vid)))


def run(db, year, make_filter=None, model_filter=None):
    session = requests.Session()
    failures = 0

    def fetch(path):
        nonlocal failures
        time.sleep(.45)
        try:
            r = session.get("https://api.nhtsa.gov/SafetyRatings/" + path, timeout=15)
            if r.status_code == 404:
                return []
            if r.status_code in (403, 429):
                raise RuntimeError(f"NHTSA stopped requests {r.status_code}")
            r.raise_for_status()
            return r.json()["Results"]
        except (requests.RequestException, KeyError) as exc:
            failures += 1
            print("failed", path, type(exc).__name__)
            if failures >= 12:
                raise RuntimeError("Repeated rating failures") from exc
            return []

    makes = sorted(MAKES, key=lambda m: (m not in ["FORD", "TOYOTA", "HONDA", "TESLA", "CHEVROLET"], m))
    for make in makes:
        if make_filter and make != make_filter:
            continue
        for row in variants(fetch, year, make, model_filter):
            with db:
                db.execute("""insert into nhtsa_safety_ratings
                    (company_id,vehicle_id,make,model,model_year,overall_rating,frontal_crash_rating,
                    side_crash_rating,rollover_rating,dedupe_hash) values(?,?,?,?,?,?,?,?,?,?)
                    on conflict(dedupe_hash) do update set overall_rating=excluded.overall_rating,
                    frontal_crash_rating=excluded.frontal_crash_rating,side_crash_rating=excluded.side_crash_rating,
                    rollover_rating=excluded.rollover_rating""", row)
        print(year, make, "cumulative", db.total_changes)
    if not db.total_changes or failures:
        raise RuntimeError(f"Check rating coverage, {failures} failed fetches")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true", required=True)
    today = dt.date.today()
    parser.add_argument("--year", type=int, default=today.year - (today - dt.date(2026, 12, 28)).days % 6)
    parser.add_argument("--make", choices=sorted(MAKES))
    parser.add_argument("--model")
    args = parser.parse_args()
    conn = sqlite3.connect(f"file:{args.database}?mode=rw", uri=True, timeout=15)
    conn.execute("pragma foreign_keys=on")
    run(conn, args.year, args.make, args.model)
