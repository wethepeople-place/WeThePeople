"""Load NHTSA vehicle campaigns and complaint metadata from official archives."""
import argparse
import datetime as dt
import pathlib
import sqlite3
import time
import zipfile

import requests

from connectors.nhtsa import _compute_hash

BRANDS = {
    "general-motors": "CHEVROLET BUICK GMC CADILLAC",
    "ford": "FORD LINCOLN", "stellantis": "CHRYSLER DODGE JEEP RAM FIAT",
    "toyota": "TOYOTA LEXUS SCION", "honda": "HONDA ACURA",
    "hyundai": "HYUNDAI GENESIS", "bmw": "BMW MINI", "volkswagen": "VOLKSWAGEN AUDI PORSCHE",
    "tesla": "TESLA", "rivian": "RIVIAN", "lucid": "LUCID",
    "paccar": "PETERBILT KENWORTH",
}
MAKES = {brand: slug for slug, brands in BRANDS.items() for brand in brands.split()}
SOURCES = {"rcl": "FLAT_RCL_POST_2010", "cmpl": "FLAT_CMPL"}
COLUMNS = {
    "rcl": "company_id,recall_number,make,model,model_year,recall_date,component,summary,"
           "consequence,remedy,manufacturer,dedupe_hash",
    "cmpl": "company_id,odi_number,make,model,model_year,date_of_complaint,crash,fire,"
            "injuries,deaths,component,dedupe_hash",
}


def parse(line, kind):
    recall = kind == "rcl"
    fields = line.rstrip(b"\r\n").split(b"\t")
    if len(fields) != (29 if recall else 51):
        return None
    start = 2 if recall else 3
    year = fields[start + 2].strip()
    if not year.isdigit() or not 2015 <= int(year) <= dt.date.today().year + 2:
        return None
    if fields[start].strip().decode("ascii", "ignore") not in MAKES:
        return None
    f = [v.decode("cp1252", "replace").strip() for v in fields[:22]]
    make, model = f[start:start+2]
    slug, number = MAKES.get(make), f[1]
    if not slug or not number or (recall and f[10] != "V"):
        return None
    try:
        day = dt.date.fromisoformat(f[15 if recall else 16]).isoformat()
    except ValueError:
        return None
    row = (slug, number, make, model, int(year), day)
    if recall:
        return row + (f[6], f[19], f[20], f[21], f[7], _compute_hash(number))
    if not number.isdigit():
        return None
    # Exclude VINs, locations and free text from the bulk complaint file.
    return row + (f[6] == "Y", f[8] == "Y",
                  int(f[9]) if f[9].isdigit() else None,
                  int(f[10]) if f[10].isdigit() else None, f[11], _compute_hash(number))


def ingest(db, folder, kind, apply, cached):
    name = SOURCES[kind]
    path = folder / (name + ".zip")
    if not cached:
        tmp = path.with_suffix(".part")
        url = f"https://static.nhtsa.gov/odi/ffdd/{kind}/{name}.zip"
        with requests.get(url, stream=True, timeout=90) as response, tmp.open("wb") as out:
            response.raise_for_status()
            for block in response.iter_content(1024*1024):
                out.write(block)
        with zipfile.ZipFile(tmp) as archive:
            archive.getinfo(name + ".txt")
        tmp.replace(path)
    valid = {r[0] for r in db.execute("select company_id from tracked_transportation_companies")}
    table = "nhtsa_recalls" if kind == "rcl" else "nhtsa_complaints"
    before = db.total_changes
    batch = []
    count = 0
    companies = set()
    sql = f"insert into {table} ({COLUMNS[kind]}) values(?,?,?,?,?,?,?,?,?,?,?,?) on conflict(dedupe_hash) do nothing"
    with zipfile.ZipFile(path) as archive, archive.open(name + ".txt") as stream:
        for line in stream:
            row = parse(line, kind)
            if not row or row[0] not in valid:
                continue
            count += 1
            companies.add(row[0])
            if apply:
                batch.append(row)
                if len(batch) == 500:
                    with db:
                        db.executemany(sql, batch)
                    batch.clear()
                    time.sleep(.04)
    if batch:
        with db:
            db.executemany(sql, batch)
    print(kind, count, "matches", len(companies), "companies", db.total_changes-before, "inserted")
    if not count:
        raise RuntimeError("No vehicle records matched")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--folder", type=pathlib.Path, default=pathlib.Path("/srv/wethepeople/data/company-sync"))
    args = parser.parse_args()
    mode = "rw" if args.apply else "ro"
    conn = sqlite3.connect(f"file:{args.database}?mode={mode}", uri=True, timeout=15)
    conn.execute("pragma foreign_keys=on")
    for source in SOURCES:
        ingest(conn, args.folder, source, args.apply, args.cached)
