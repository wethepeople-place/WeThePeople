"""Import new openFDA recalls for exact recalling firms, across product types."""
import argparse
import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

import requests

from connectors.openfda import _compute_hash


def normalize(name):
    return re.sub("[^a-z0-9]", "", name.lower())


def firms(db):
    names = defaultdict(set)
    for company, name in db.execute("SELECT company_id,display_name FROM tracked_companies WHERE is_active=1"):
        if len(normalize(name)) >= 6:
            names[normalize(name)].add(company)
        if company == "teva" and name == "Teva Pharmaceutical Industries":
            names["tevapharmaceuticalsusainc"].add(company)
    return {name: next(iter(ids)) for name, ids in names.items() if len(ids) == 1}


def save(db, names, product, raw, apply):
    company = names.get(normalize(raw["recalling_firm"]))
    if not company:
        return "unmatched"
    number = raw["recall_number"]
    if not number:
        raise ValueError("Missing recall ID")
    desc = raw["product_description"][:500]
    digest = _compute_hash(number + desc[:80])
    old = db.execute("SELECT company_id FROM fda_recalls WHERE recall_number=? OR dedupe_hash=?",
                     (number, digest)).fetchone()
    if old:
        return "existing" if old[0] == company else "ownership_review"
    started = datetime.strptime(raw["recall_initiation_date"], "%Y%m%d").date().isoformat()
    if apply:
        db.execute("""INSERT INTO fda_recalls
            (company_id,recall_number,classification,recall_initiation_date,product_description,
             reason_for_recall,status,raw_json,dedupe_hash) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (company, number, raw.get("classification"), started, desc,
                    raw["reason_for_recall"][:500], raw.get("status"),
                    json.dumps(dict(raw, _wtp_product_type=product)), digest))
    return "new"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("database")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    db = sqlite3.connect(args.database, timeout=30)
    names = firms(db)
    today = date.today()
    since = today - timedelta(days=40)
    for product in ("drug", "device", "food"):
        time.sleep(1)
        result = requests.get(f"https://api.fda.gov/{product}/enforcement.json",
                              params={"search": f"report_date:[{since:%Y%m%d} TO {today:%Y%m%d}]",
                                      "limit": 1000}, timeout=60)
        result.raise_for_status()
        data = result.json()
        if len(data["results"]) != data["meta"]["results"]["total"]:
            raise ValueError("Incomplete recall window")
        with db:
            counts = Counter(save(db, names, product, item, args.apply) for item in data["results"])
        print(product, data["meta"]["last_updated"], dict(counts))


if __name__ == "__main__":
    main()
