"""Load the official FuelEconomy.gov vehicle CSV when available."""
import argparse
import csv
import io
import sqlite3
import zipfile

import requests

from connectors.fueleconomy import _compute_hash

if __package__:
    from .refresh_company_vehicles import MAKES
else:
    from refresh_company_vehicles import MAKES


def vehicle(row):
    make = row["make"].upper()
    if make not in MAKES or int(row["year"]) < 2015 or not row["id"].isdigit():
        return None

    def number(key):
        value = float(row.get(key) or -1)
        return value if value >= 0 else None

    return (MAKES[make], row["id"], int(row["year"]), row["make"], row["model"],
            number("city08"), number("highway08"), number("comb08"), number("co2TailpipeGpm"),
            row["fuelType"], row["VClass"], number("ghgScore"), _compute_hash(row["id"]))


def download(dataset="vehicles"):
    for host in ("www.fueleconomy.gov", "mpg3.dmz.ornl.gov"):
        try:
            response = requests.get(f"https://{host}/feg/epadata/{dataset}.csv.zip", timeout=90)
        except (requests.ConnectionError, requests.Timeout) as exc:
            print(f"{host} unavailable ({type(exc).__name__})")
            continue
        if response.status_code in (502, 503, 504):
            print(f"{host} unavailable (HTTP {response.status_code})")
            continue
        response.raise_for_status()
        print("Vehicle data source", host)
        return response.content
    print("Vehicle data temporarily unavailable. Existing records preserved.")
    raise SystemExit(75)


def smog_scores(records, vehicle_ids):
    """The API has one slot. Require agreement across sales areas for primary fuel."""
    scores = {}
    for row in records:
        key = row["id"]
        if key not in vehicle_ids:
            continue
        value = float(row["score"])
        if value == -1:
            continue
        if not value.is_integer() or not 1 <= value <= 10:
            raise ValueError("Invalid EPA smog rating")
        scores.setdefault(key, set()).add(int(value))
    if not scores:
        raise ValueError("No matching EPA emissions records")
    return {key: next(iter(values)) if len(values) == 1 else None
            for key, values in scores.items()}


def update_smog(db, rows, scores):
    with db:
        db.executemany("""update fuel_economy_vehicles set smog_rating=?
            where dedupe_hash=? and vehicle_id=? and company_id=? and smog_rating is not ?""",
            ((scores[row[1]], row[-1], row[1], row[0], scores[row[1]])
             for row in rows if row[1] in scores))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true", required=True)
    args = parser.parse_args()
    with zipfile.ZipFile(io.BytesIO(download())) as archive, archive.open("vehicles.csv") as f:
        rows = [v for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")) if (v := vehicle(r))]
    if not rows or len({row[1] for row in rows}) != len(rows):
        raise RuntimeError("Empty or duplicate vehicle data")
    db = sqlite3.connect(f"file:{args.database}?mode=rw", uri=True, timeout=15)
    db.execute("pragma foreign_keys=on")
    with db:
        db.executemany("""insert into fuel_economy_vehicles(company_id,vehicle_id,year,make,model,
           mpg_city,mpg_highway,mpg_combined,co2_tailpipe,fuel_type,vehicle_class,ghg_score,dedupe_hash)
           values(?,?,?,?,?,?,?,?,?,?,?,?,?) on conflict(dedupe_hash) do nothing""", rows)
    print("fuel economy records inserted", db.total_changes)

    with zipfile.ZipFile(io.BytesIO(download("emissions"))) as archive, archive.open("emissions.csv") as f:
        scores = smog_scores(csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")),
                             {row[1] for row in rows})
    before = db.total_changes
    update_smog(db, rows, scores)
    print("smog ratings changed", db.total_changes - before, "ambiguous",
          sum(v is None for v in scores.values()), "missing", len(rows) - len(scores))
